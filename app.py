from __future__ import annotations

import base64
import asyncio
import hashlib
import ipaddress
import json
import os
import smtplib
from email.message import EmailMessage
from email.utils import getaddresses
import re
import socket
import ssl
import secrets
import shlex
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

import paramiko
from cryptography.fernet import Fernet
import requests
from dotenv import load_dotenv
from apscheduler.schedulers.background import BackgroundScheduler
from flask import Flask, flash, g, jsonify, redirect, render_template, request, session, url_for
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import check_password_hash, generate_password_hash

APP_DIR = Path(__file__).resolve().parent
load_dotenv(APP_DIR / ".env")
DB_PATH = os.environ.get("NM_DATABASE", str(APP_DIR / "network-monitor.sqlite3"))
POLL_SECONDS = max(3, int(os.environ.get("NM_POLL_SECONDS", "5")))
app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("NM_SECRET_KEY") or secrets.token_hex(32),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("NM_COOKIE_SECURE", "0") == "1",
    PERMANENT_SESSION_LIFETIME=8 * 60 * 60,
    MAX_CONTENT_LENGTH=1 * 1024 * 1024,
)
CSRFProtect(app)
scheduler = BackgroundScheduler(daemon=True)
telegram_offset = 0
telegram_lock = threading.Lock()
update_lock = threading.Lock()
update_status = {"state": "bereit", "message": "Bereit für eine Updateprüfung.", "started_at": ""}
login_attempts = {}
login_attempts_lock = threading.Lock()
LOGIN_WINDOW_SECONDS = 900
LOGIN_MAX_ATTEMPTS = 5


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db():
    if "db" not in g:
        Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
        g.db = sqlite3.connect(DB_PATH, timeout=15)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


@app.teardown_appcontext
def close_db(_error=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.executescript("""
    PRAGMA foreign_keys=ON;
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS telegram_outbox(id INTEGER PRIMARY KEY, payload TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, next_attempt REAL NOT NULL, created_at TEXT NOT NULL, last_error TEXT DEFAULT '', fallback_after REAL NOT NULL DEFAULT 0, email_fallback_sent INTEGER NOT NULL DEFAULT 0, email_next_attempt REAL NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS sites(id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS devices(id INTEGER PRIMARY KEY, site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE, name TEXT NOT NULL, address TEXT NOT NULL, device_type TEXT NOT NULL DEFAULT 'other', notes TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS checks(id INTEGER PRIMARY KEY, device_id INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE, name TEXT NOT NULL, check_type TEXT NOT NULL CHECK(check_type IN ('ping','systemd','snmp','mikrotik_rssi')), target TEXT NOT NULL, ssh_host TEXT DEFAULT '', ssh_user TEXT DEFAULT '', ssh_port INTEGER DEFAULT 22, interval_seconds INTEGER NOT NULL DEFAULT 300, failure_threshold INTEGER NOT NULL DEFAULT 3, enabled INTEGER NOT NULL DEFAULT 1, last_status TEXT DEFAULT 'unknown', last_message TEXT DEFAULT '', last_checked TEXT DEFAULT '', failures INTEGER NOT NULL DEFAULT 0, incident_since TEXT DEFAULT '', alert_message_id INTEGER DEFAULT NULL, ping_avg_ms REAL, ping_max_ms REAL, ping_count INTEGER, snmp_username TEXT DEFAULT '', snmp_auth_encrypted TEXT DEFAULT '', snmp_priv_encrypted TEXT DEFAULT '', snmp_unit TEXT DEFAULT '', snmp_min_value REAL, snmp_threshold_operator TEXT DEFAULT '', snmp_threshold_value REAL);
    CREATE TABLE IF NOT EXISTS mikrotik_api_credentials(device_id INTEGER PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE, username TEXT NOT NULL, password_encrypted TEXT NOT NULL, port INTEGER NOT NULL DEFAULT 8728, use_tls INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS snmp_device_credentials(device_id INTEGER PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE, username TEXT NOT NULL, auth_encrypted TEXT NOT NULL, priv_encrypted TEXT NOT NULL, auth_protocol TEXT NOT NULL DEFAULT 'SHA1');
    CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, check_id INTEGER, device_name TEXT NOT NULL, check_name TEXT NOT NULL, state TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS activity_log(id INTEGER PRIMARY KEY, check_id INTEGER, check_type TEXT NOT NULL, site_name TEXT NOT NULL, device_name TEXT NOT NULL, check_name TEXT NOT NULL, state TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL);
    """)
    outbox_columns = {row[1] for row in conn.execute("PRAGMA table_info(telegram_outbox)")}
    for name, sql_type in (("fallback_after", "REAL NOT NULL DEFAULT 0"),
                           ("email_fallback_sent", "INTEGER NOT NULL DEFAULT 0"),
                           ("email_next_attempt", "REAL NOT NULL DEFAULT 0")):
        if name not in outbox_columns:
            conn.execute(f"ALTER TABLE telegram_outbox ADD COLUMN {name} {sql_type}")
    site_columns = {row[1] for row in conn.execute("PRAGMA table_info(sites)")}
    if "sort_order" not in site_columns:
        conn.execute("ALTER TABLE sites ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0")
        for position, row in enumerate(conn.execute("SELECT id FROM sites ORDER BY id").fetchall()):
            conn.execute("UPDATE sites SET sort_order=? WHERE id=?", (position, row[0]))
    device_columns = {row[1] for row in conn.execute("PRAGMA table_info(devices)")}
    if "sort_order" not in device_columns:
        conn.execute("ALTER TABLE devices ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0")
        for position, row in enumerate(conn.execute("SELECT id FROM devices ORDER BY id").fetchall()):
            conn.execute("UPDATE devices SET sort_order=? WHERE id=?", (position, row[0]))
    event_columns = {row[1] for row in conn.execute("PRAGMA table_info(events)")}
    if "check_type" not in event_columns:
        conn.execute("ALTER TABLE events ADD COLUMN check_type TEXT NOT NULL DEFAULT 'ping'")
    columns = {row[1] for row in conn.execute("PRAGMA table_info(checks)")}
    for name, sql_type in (("ping_avg_ms", "REAL"), ("ping_max_ms", "REAL"), ("ping_count", "INTEGER"),
                           ("snmp_username", "TEXT DEFAULT ''"), ("snmp_auth_encrypted", "TEXT DEFAULT ''"),
                           ("snmp_priv_encrypted", "TEXT DEFAULT ''"), ("snmp_unit", "TEXT DEFAULT ''"), ("snmp_auth_protocol", "TEXT DEFAULT 'SHA1'"), ("snmp_min_value", "REAL"), ("snmp_threshold_operator", "TEXT DEFAULT ''"), ("snmp_threshold_value", "REAL"), ("email_enabled", "INTEGER NOT NULL DEFAULT 0"), ("email_recipients", "TEXT DEFAULT ''")):
        if name not in columns:
            conn.execute(f"ALTER TABLE checks ADD COLUMN {name} {sql_type}")
    # Alte SQLite-Tabellen hatten einen CHECK-Constraint nur für ping/systemd.
    # Tabelle kontrolliert migrieren, damit bestehende Prüfungen erhalten bleiben.
    schema = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='checks'").fetchone()[0]
    if "mikrotik_rssi" not in schema:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("""CREATE TABLE checks_new(
            id INTEGER PRIMARY KEY, device_id INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
            name TEXT NOT NULL, check_type TEXT NOT NULL CHECK(check_type IN ('ping','systemd','snmp','mikrotik_rssi')),
            target TEXT NOT NULL, ssh_host TEXT DEFAULT '', ssh_user TEXT DEFAULT '', ssh_port INTEGER DEFAULT 22,
            interval_seconds INTEGER NOT NULL DEFAULT 300, failure_threshold INTEGER NOT NULL DEFAULT 3,
            enabled INTEGER NOT NULL DEFAULT 1, last_status TEXT DEFAULT 'unknown', last_message TEXT DEFAULT '',
            last_checked TEXT DEFAULT '', failures INTEGER NOT NULL DEFAULT 0, incident_since TEXT DEFAULT '',
            alert_message_id INTEGER DEFAULT NULL, ping_avg_ms REAL, ping_max_ms REAL, ping_count INTEGER,
            snmp_username TEXT DEFAULT '', snmp_auth_encrypted TEXT DEFAULT '', snmp_priv_encrypted TEXT DEFAULT '',
            snmp_unit TEXT DEFAULT '', snmp_auth_protocol TEXT DEFAULT 'SHA1', snmp_min_value REAL, snmp_threshold_operator TEXT DEFAULT '', snmp_threshold_value REAL,
            email_enabled INTEGER NOT NULL DEFAULT 0, email_recipients TEXT DEFAULT '')""")
        conn.execute("""INSERT INTO checks_new SELECT id,device_id,name,check_type,target,ssh_host,ssh_user,ssh_port,
            interval_seconds,failure_threshold,enabled,last_status,last_message,last_checked,failures,incident_since,
            alert_message_id,ping_avg_ms,ping_max_ms,ping_count,snmp_username,snmp_auth_encrypted,snmp_priv_encrypted,snmp_unit,snmp_auth_protocol,snmp_min_value,snmp_threshold_operator,snmp_threshold_value,email_enabled,email_recipients
            FROM checks""")
        conn.execute("DROP TABLE checks")
        conn.execute("ALTER TABLE checks_new RENAME TO checks")
        conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("""UPDATE checks SET snmp_threshold_operator='<', snmp_threshold_value=snmp_min_value WHERE snmp_min_value IS NOT NULL AND (snmp_threshold_operator IS NULL OR snmp_threshold_operator='')""")
    conn.execute("""INSERT OR IGNORE INTO snmp_device_credentials(device_id,username,auth_encrypted,priv_encrypted,auth_protocol)
        SELECT c.device_id,c.snmp_username,c.snmp_auth_encrypted,c.snmp_priv_encrypted,COALESCE(NULLIF(c.snmp_auth_protocol,''),'SHA1')
        FROM checks c WHERE c.check_type='snmp' AND c.snmp_username<>'' AND c.snmp_auth_encrypted<>'' AND c.snmp_priv_encrypted<>'' GROUP BY c.device_id""")
    conn.commit()
    conn.close()


def setting(key, default=""):
    row = db().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key, value):
    db().execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
    db().commit()


def logged_in(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("login", next=request.path))
        return fn(*args, **kwargs)
    return wrapper


def telegram_send(text, buttons=None):
    """Sendet Telegram-Nachrichten mit kurzen Sofort-Wiederholungen und dauerhaftem Outbox-Fallback."""
    token = setting_from_worker("telegram_token")
    chat = setting_from_worker("telegram_chat_id")
    if not token or not chat:
        app.logger.warning("Telegram send skipped: Bot-Token oder Chat-ID fehlt")
        return None

    payload = {"chat_id": chat, "text": text, "disable_web_page_preview": True}
    if buttons:
        payload["reply_markup"] = {"inline_keyboard": buttons}

    last_error = "Unbekannter Telegram-Fehler"
    for attempt in range(3):
        try:
            response = requests.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json=payload, timeout=10
            )
            response.raise_for_status()
            result = response.json()
            if not result.get("ok"):
                raise RuntimeError(result.get("description", "Telegram API meldet keinen Erfolg"))
            return result.get("result", {}).get("message_id")
        except (requests.RequestException, ValueError, RuntimeError) as exc:
            last_error = str(exc)
            app.logger.warning(
                "Telegram send attempt %s/3 failed: %s", attempt + 1, last_error
            )
            if attempt < 2:
                time.sleep(1 + attempt)

    # Fehler bleibt dauerhaft gespeichert und wird vom Outbox-Job erneut versucht.
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute(
            "INSERT INTO telegram_outbox(payload,attempts,next_attempt,created_at,last_error,fallback_after) VALUES(?,0,?,?,?,?)",
            (json.dumps(payload, ensure_ascii=False), time.time() + 15, now(), last_error, time.time() + 900),
        )
        conn.commit()
        conn.close()
        app.logger.error("Telegram message queued for retry after send failure")
    except Exception:
        app.logger.exception("Could not persist failed Telegram message")
    return None


def telegram_outbox_tick():
    """Versendet wartende Telegram-Nachrichten erneut; begrenzt die Retry-Frequenz."""
    token = setting_from_worker("telegram_token")
    if not token:
        return
    conn = sqlite3.connect(DB_PATH, timeout=15)
    try:
        rows = conn.execute(
            "SELECT id,payload,attempts,last_error,fallback_after,email_fallback_sent,email_next_attempt "
            "FROM telegram_outbox WHERE next_attempt<=? ORDER BY id LIMIT 10",
            (time.time(),),
        ).fetchall()
        for row_id, raw_payload, attempts, previous_error, fallback_after, email_sent, email_next_attempt in rows:
            payload = {}
            try:
                payload = json.loads(raw_payload)
                response = requests.post(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    json=payload, timeout=10
                )
                response.raise_for_status()
                result = response.json()
                if not result.get("ok"):
                    raise RuntimeError(result.get("description", "Telegram API meldet keinen Erfolg"))
                conn.execute("DELETE FROM telegram_outbox WHERE id=?", (row_id,))
                app.logger.info("Queued Telegram message %s delivered after %s retries", row_id, attempts)
            except (requests.RequestException, ValueError, RuntimeError) as exc:
                current_time = time.time()
                next_attempt = current_time + min(900, 15 * (2 ** min(attempts, 6)))
                conn.execute(
                    "UPDATE telegram_outbox SET attempts=?,next_attempt=?,last_error=? WHERE id=?",
                    (attempts + 1, next_attempt, str(exc)[:1000], row_id),
                )
                app.logger.warning("Telegram queued message %s retry %s failed: %s", row_id, attempts + 1, exc)

                # Nach 15 Minuten ohne Telegram-Zustellung einmalig eine E-Mail-Kopie senden.
                if not email_sent and current_time >= fallback_after and current_time >= email_next_attempt:
                    try:
                        message_text = str(payload.get("text") or "(Telegram-Nachricht ohne Textinhalt)")
                    except (ValueError, TypeError, UnboundLocalError):
                        message_text = "(Telegram-Nachricht konnte nicht aus der Outbox gelesen werden)"
                    email_body = (
                        "NOTFALLINFORMATION – Telegram-Nachricht nicht zugestellt\n\n"
                        "Der Network Monitor konnte die folgende Warnung innerhalb von 15 Minuten "
                        "nicht über Telegram versenden. Deshalb wird diese Kopie per E-Mail zugestellt.\n\n"
                        "Ursprüngliche Warnung:\n"
                        "----------------------------------------\n"
                        f"{message_text}\n"
                        "----------------------------------------\n\n"
                        f"Letzter Telegram-Fehler: {str(exc)[:1000]}\n"
                    )
                    try:
                        with app.app_context():
                            recipients = email_recipients_from_text(setting("email_central_recipient"))
                            email_ok, email_detail = send_email(
                                "NOTFALL – Network Monitor: Telegram-Versand fehlgeschlagen",
                                email_body, recipients
                            )
                        if email_ok:
                            conn.execute(
                                "UPDATE telegram_outbox SET email_fallback_sent=1 WHERE id=?",
                                (row_id,),
                            )
                            app.logger.error("Emergency email fallback sent for Telegram outbox message %s", row_id)
                        else:
                            conn.execute(
                                "UPDATE telegram_outbox SET email_next_attempt=? WHERE id=?",
                                (current_time + 300, row_id),
                            )
                            app.logger.error(
                                "Emergency email fallback for Telegram outbox message %s failed: %s",
                                row_id, email_detail
                            )
                    except Exception:
                        conn.execute(
                            "UPDATE telegram_outbox SET email_next_attempt=? WHERE id=?",
                            (current_time + 300, row_id),
                        )
                        app.logger.exception(
                            "Emergency email fallback for Telegram outbox message %s raised an exception",
                            row_id
                        )
        conn.commit()
    finally:
        conn.close()


def snmp_fernet():
    key_path = Path(DB_PATH).parent / ".snmp-fernet.key"
    key_path.parent.mkdir(parents=True, exist_ok=True)
    if not key_path.exists():
        key_path.write_bytes(Fernet.generate_key())
        os.chmod(key_path, 0o600)
    else:
        os.chmod(key_path, 0o600)
    return Fernet(key_path.read_bytes())


def encrypt_snmp_secret(value):
    return snmp_fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_snmp_secret(value):
    if not value:
        raise ValueError("SNMPv3-Zugangsdaten fehlen. Bitte Prüfung bearbeiten und Zugangsdaten neu speichern.")
    return snmp_fernet().decrypt(value.encode("ascii")).decode("utf-8")


async def snmp_get_async(host, oid, username, auth_password, priv_password, auth_protocol):
    from pysnmp.hlapi.v3arch.asyncio import (
        SnmpEngine, UsmUserData, UdpTransportTarget, ContextData,
        ObjectType, ObjectIdentity, get_cmd,
        USM_AUTH_HMAC96_MD5, USM_AUTH_HMAC96_SHA, USM_AUTH_HMAC128_SHA224,
        USM_AUTH_HMAC192_SHA256, USM_AUTH_HMAC256_SHA384, USM_AUTH_HMAC384_SHA512, USM_PRIV_CFB128_AES,
    )
    auth_protocols = {
        "MD5": USM_AUTH_HMAC96_MD5,
        "SHA1": USM_AUTH_HMAC96_SHA,
        "SHA224": USM_AUTH_HMAC128_SHA224,
        "SHA256": USM_AUTH_HMAC192_SHA256,
        "SHA384": USM_AUTH_HMAC256_SHA384,
        "SHA512": USM_AUTH_HMAC384_SHA512,
    }
    if auth_protocol not in auth_protocols:
        raise ValueError("Unbekanntes SNMPv3-Authentifizierungsverfahren.")
    engine = SnmpEngine()
    try:
        error_indication, error_status, error_index, var_binds = await get_cmd(
            engine,
            UsmUserData(username, authKey=auth_password, privKey=priv_password,
                        authProtocol=auth_protocols[auth_protocol], privProtocol=USM_PRIV_CFB128_AES),
            await UdpTransportTarget.create((host, 161), timeout=3, retries=1),
            ContextData(),
            ObjectType(ObjectIdentity(oid)),
        )
        if error_indication:
            raise RuntimeError(str(error_indication))
        if error_status:
            raise RuntimeError(f"{error_status.prettyPrint()} bei {error_index}")
        if not var_binds:
            raise RuntimeError("SNMP-Agent lieferte keinen Wert.")
        returned_oid, value = var_binds[0]
        if value is None or value.__class__.__name__ in ("NoSuchObject", "NoSuchInstance", "EndOfMibView"):
            raise RuntimeError("OID ist auf diesem Gerät nicht verfügbar.")
        return str(value.prettyPrint())
    finally:
        engine.close_dispatcher()




MIKROTIK_GAUGE_ROOT = "1.3.6.1.4.1.14988.1.1.3.100"
MIKROTIK_GAUGE_VALUE_BASE = MIKROTIK_GAUGE_ROOT + ".1.3"
MIKROTIK_GAUGE_UNITS = {1: ("°C", 1), 2: ("U/min", 1), 3: ("dV", 10), 4: ("dA", 10), 5: ("dW", 10), 6: ("Status", 1)}


async def snmp_discover_mikrotik_async(host, username, auth_password, priv_password, auth_protocol):
    from pysnmp.hlapi.v3arch.asyncio import (
        SnmpEngine, UsmUserData, UdpTransportTarget, ContextData,
        ObjectType, ObjectIdentity, bulk_cmd,
        USM_AUTH_HMAC96_MD5, USM_AUTH_HMAC96_SHA, USM_AUTH_HMAC128_SHA224,
        USM_AUTH_HMAC192_SHA256, USM_AUTH_HMAC256_SHA384, USM_AUTH_HMAC384_SHA512, USM_PRIV_CFB128_AES,
    )
    auth_protocols = {
        "MD5": USM_AUTH_HMAC96_MD5, "SHA1": USM_AUTH_HMAC96_SHA,
        "SHA224": USM_AUTH_HMAC128_SHA224, "SHA256": USM_AUTH_HMAC192_SHA256,
        "SHA384": USM_AUTH_HMAC256_SHA384, "SHA512": USM_AUTH_HMAC384_SHA512,
    }
    if auth_protocol not in auth_protocols:
        raise ValueError("Unbekanntes SNMPv3-Authentifizierungsverfahren.")
    engine = SnmpEngine()
    columns = {}
    cursor = MIKROTIK_GAUGE_ROOT
    try:
        target = await UdpTransportTarget.create((host, 161), timeout=3, retries=1)
        for _ in range(20):
            error_indication, error_status, error_index, var_binds = await bulk_cmd(
                engine,
                UsmUserData(username, authKey=auth_password, privKey=priv_password,
                            authProtocol=auth_protocols[auth_protocol], privProtocol=USM_PRIV_CFB128_AES),
                target, ContextData(), 0, 25, ObjectType(ObjectIdentity(cursor)),
            )
            if error_indication:
                raise RuntimeError(str(error_indication))
            if error_status:
                raise RuntimeError(f"{error_status.prettyPrint()} bei {error_index}")
            if not var_binds:
                break
            advanced = False
            for returned_oid, value in var_binds:
                oid = str(returned_oid).lstrip(".")
                if not oid.startswith(MIKROTIK_GAUGE_ROOT + "."):
                    continue
                suffix = oid[len(MIKROTIK_GAUGE_ROOT) + 1:].split(".")
                if len(suffix) != 3 or suffix[0] != "1" or not suffix[1].isdigit() or not suffix[2].isdigit():
                    continue
                column, index = int(suffix[1]), int(suffix[2])
                if column not in (1, 2, 3, 4):
                    continue
                if value.__class__.__name__ in ("NoSuchObject", "NoSuchInstance", "EndOfMibView"):
                    continue
                columns.setdefault(index, {})[column] = str(value.prettyPrint()).strip().strip('"')
                cursor = oid
                advanced = True
            if not advanced:
                break
        sensors = []
        for index, row in sorted(columns.items()):
            name, raw_value, raw_unit = row.get(2), row.get(3), row.get(4)
            if not name or raw_value is None or raw_unit is None:
                continue
            try:
                unit_match = re.search(r"-?\d+", raw_unit)
                if not unit_match:
                    raise ValueError("Unbekannter MIB-Einheitencode")
                unit_code = int(unit_match.group(0))
                divisor = MIKROTIK_GAUGE_UNITS[unit_code][1]
                unit = MIKROTIK_GAUGE_UNITS[unit_code][0]
                numeric = float(raw_value)
                shown = numeric / divisor
                if unit_code == 3: unit = "V"
                elif unit_code == 4: unit = "A"
                elif unit_code == 5: unit = "W"
                current = f"{shown:g} {unit}"
            except (ValueError, TypeError, KeyError):
                unit_code, unit, current = 0, "Unbekannt", raw_value
            sensors.append({"index": index, "name": name, "oid": f"{MIKROTIK_GAUGE_VALUE_BASE}.{index}",
                            "raw_value": raw_value, "unit_code": unit_code, "unit": unit,
                            "stored_unit": {1: "°C", 2: "U/min", 3: "dV", 4: "dA", 5: "dW", 6: "Status"}.get(unit_code, ""),
                            "current": current})
        if not sensors:
            raise RuntimeError("Der Router hat keine vollständigen Sensorzeilen in mtxrGaugeTable geliefert. Prüfe RouterOS-Version und SNMP-Berechtigungen.")
        return sensors
    finally:
        engine.close_dispatcher()


def discover_mikrotik_sensors(device, profile):
    return asyncio.run(snmp_discover_mikrotik_async(
        device["address"], profile["username"], decrypt_snmp_secret(profile["auth_encrypted"]),
        decrypt_snmp_secret(profile["priv_encrypted"]), profile["auth_protocol"] or "SHA1",
    ))


def run_snmp_check(check):
    try:
        oid = check["target"].strip().lstrip(".")
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", oid):
            raise ValueError("Ungültige numerische SNMP-OID.")
        value = asyncio.run(snmp_get_async(
            check["device_address"], oid, check["snmp_username"],
            decrypt_snmp_secret(check["snmp_auth_encrypted"]),
            decrypt_snmp_secret(check["snmp_priv_encrypted"]), check["snmp_auth_protocol"] or "SHA1",
        ))
        try:
            number = float(value)
            unit = check["snmp_unit"]
            if unit in ("dV", "dA", "dW"):
                number /= 10
                unit = {"dV": "V", "dA": "A", "dW": "W"}[unit]
            elif unit == "V" and (
                oid == "1.3.6.1.4.1.14988.1.1.3.8.0"
                or oid in {
                    "1.3.6.1.4.1.14988.1.1.3.100.1.3.7201",
                    "1.3.6.1.4.1.14988.1.1.3.100.1.3.7202",
                    "1.3.6.1.4.1.14988.1.1.3.100.1.3.7203",
                }
            ):
                number /= 10
            elif unit == "°C" and oid == "1.3.6.1.4.1.14988.1.1.3.10.0":
                number /= 10
            operator = check["snmp_threshold_operator"] if "snmp_threshold_operator" in check.keys() else ""
            threshold = check["snmp_threshold_value"] if "snmp_threshold_value" in check.keys() else None
            if threshold is None and "snmp_min_value" in check.keys() and check["snmp_min_value"] is not None:
                operator, threshold = "<", check["snmp_min_value"]
            if threshold is not None and operator in ("<", ">"):
                triggered = number < threshold if operator == "<" else number > threshold
                if triggered:
                    direction = "unter" if operator == "<" else "über"
                    return False, f"SNMP: Messwert {number:g} {unit} {direction} Grenzwert {threshold:g} {unit}", None, None, None
            display = f"{number:g} {unit}".strip()
        except (ValueError, TypeError):
            display = value
        return True, f"SNMP: {display}", None, None, None
    except Exception as exc:
        return False, f"SNMP: {str(exc)[:240]}", None, None, None


def fetch_mikrotik_wireless_peers(host, username, password, port=8728, use_tls=False):
    from librouteros import connect
    wrapper = (lambda sock: ssl.create_default_context().wrap_socket(sock, server_hostname=host)) if use_tls else None
    api = connect(host=host, username=username, password=password, port=int(port or 8728), timeout=6, ssl_wrapper=wrapper)
    try:
        found = {}
        for path in ('/interface/wireless/registration-table', '/interface/wifi/registration-table'):
            try:
                for row in api.path(path):
                    mac = str(row.get('mac-address', '')).strip().lower()
                    if mac: found[(mac, str(row.get('interface', '')))] = {'mac': mac, 'radio_name': str(row.get('radio-name') or row.get('radio_name') or row.get('remote-address') or '').strip(), 'interface': str(row.get('interface', '')), 'ssid': str(row.get('ssid', '')), 'signal': str(row.get('signal-strength') or row.get('signal') or '')}
            except Exception: pass
        return sorted(found.values(), key=lambda p: (p['interface'], p['mac']))
    finally: api.close()

def run_mikrotik_rssi_check(check):
    from librouteros import connect
    host = check['device_address']
    try:
        api = connect(host=host, username=check['api_username'], password=decrypt_snmp_secret(check['api_password_encrypted']), port=int(check['api_port'] or 8728), timeout=5, ssl_wrapper=(lambda sock: ssl.create_default_context().wrap_socket(sock, server_hostname=host)) if check['api_use_tls'] else None)
        try:
            peers = []
            for path in ('/interface/wireless/registration-table', '/interface/wifi/registration-table'):
                try: peers.extend(list(api.path(path)))
                except Exception: pass
        finally: api.close()
        mac = check['target'].strip().lower()
        peer = next((p for p in peers if str(p.get('mac-address', '')).lower() == mac), None)
        if peer is None: return False, f'MikroTik WLAN: {mac} ist nicht registriert (Verbindung unterbrochen).', None, None, None
        raw = str(peer.get('signal-strength') or peer.get('signal') or '')
        match = re.search(r'-?\d+(?:\.\d+)?', raw)
        if not match: return False, 'MikroTik WLAN: Verbindung vorhanden, aber RSSI nicht verfügbar.', None, None, None
        rssi = float(match.group(0))
        op, limit = check['snmp_threshold_operator'], check['snmp_threshold_value']
        if limit is not None and op in ('<', '>') and ((op == '<' and rssi < float(limit)) or (op == '>' and rssi > float(limit))):
            direction = "unterschreitet" if op == "<" else "überschreitet"
            return False, f'MikroTik WLAN: RSSI {rssi:g} dBm {direction} Grenzwert {float(limit):g} dBm.', None, None, None
        radio_name = str(peer.get('radio-name') or peer.get('radio_name') or '').strip()
        peer_label = f"{radio_name} · " if radio_name else ""
        return True, f"MikroTik WLAN: {rssi:g} dBm · {peer_label}{peer.get('interface', '')} · {mac}", None, None, None
    except Exception as exc: return False, f'MikroTik API: {str(exc)[:200]}', None, None, None


def check_status_label(check_type, status, message=""):
    if not status or status == "unknown":
        return "Unbekannt"
    if check_type == "systemd":
        return "Aktiv" if status == "online" else "Nicht aktiv"
    if check_type == "snmp":
        return "OK" if status == "online" else "Fehler"
    if check_type == "mikrotik_rssi":
        if status == "online":
            return "Verbunden"
        if "unterschreitet" in (message or "").lower():
            return "Signal schwach"
        return "Nicht Verbunden"
    return {"online": "Online", "offline": "Offline", "warning": "Warnung"}.get(status, "Unbekannt")


def check_status_class(check_type, status, message=""):
    if check_type == "mikrotik_rssi" and status != "online" and "unterschreitet" in (message or "").lower():
        return "warning"
    return status or "unknown"


app.jinja_env.globals["check_status_label"] = check_status_label
app.jinja_env.globals["check_status_class"] = check_status_class

def run_check(check):
    if check['check_type'] == 'mikrotik_rssi': return run_mikrotik_rssi_check(check)
    if check["check_type"] == "snmp":
        return run_snmp_check(check)
    if check["check_type"] == "ping":
        # Ping-Prüfungen verwenden immer die am Gerät hinterlegte Adresse.
        # Vier Echo-Requests pro Messvorgang; Auswertung aus der ping-Zusammenfassung.
        command = ["ping", "-n", "-c", "4", "-W", "2", "--", check["device_address"]]
    else:
        host = check["ssh_host"] or check["device_address"]
        port = str(check["ssh_port"] or 22)
        unit = check["target"]
        # Values are individual argv items; no shell is used locally or remotely.
        remote = "systemctl show " + shlex.quote(unit) + " --property=ActiveState --value"
        command = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "-o", "StrictHostKeyChecking=yes",
                   "-o", "UserKnownHostsFile=/var/lib/network-monitor/.ssh/known_hosts", "-o", "GlobalKnownHostsFile=/dev/null",
                   "-p", port, f"{check['ssh_user']}@{host}", remote]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=12)
        if check["check_type"] == "ping":
            # stdout und stderr mit einem echten Zeilenumbruch zusammenführen.
            # Einige ping-Versionen hängen bei Paketverlust eine interne
            # "pipe N"-Diagnose an; diese ist für die Alarmmeldung nicht relevant.
            output = result.stdout + "\n" + result.stderr
            output = "\n".join(
                line for line in output.splitlines()
                if not re.fullmatch(r"\s*pipe\s*\d+\s*", line, re.IGNORECASE)
            )
            match = re.search(r"(?:round-trip|rtt) min/avg/max/(?:mdev|stddev) = ([0-9.]+)/([0-9.]+)/([0-9.]+)/", output)
            avg_ms = float(match.group(2)) if match else None
            max_ms = float(match.group(3)) if match else None
            count_match = re.search(r"(\d+) packets transmitted, (\d+) (?:packets )?received", output)
            replies = int(count_match.group(2)) if count_match else (4 if result.returncode == 0 else 0)
            ok = result.returncode == 0 and replies > 0
            if ok and avg_ms is not None and max_ms is not None:
                message = f"Antworten: {replies}/4 · Ø {avg_ms:.2f} ms · Max. {max_ms:.2f} ms"
            elif ok:
                message = f"Antworten: {replies}/4"
            else:
                message = output.strip()[-300:] or "Ping fehlgeschlagen"
            return ok, message, avg_ms, max_ms, replies
        state = result.stdout.strip()
        ok = result.returncode == 0 and state == "active"
        return ok, f"systemd: {state or result.stderr.strip() or 'keine Antwort'}", None, None, None
    except (subprocess.TimeoutExpired, OSError) as exc:
        return False, str(exc), None, None, None


def record_event(check, device_name, state, message):
    db().execute("INSERT INTO events(check_id,device_name,check_name,state,message,created_at,check_type) VALUES(?,?,?,?,?,?,?)",
                 (check["id"], device_name, check["name"], state, message, now(), check["check_type"]))
    db().commit()


check_locks = {}
check_locks_guard = threading.Lock()


def check_lock(check_id):
    with check_locks_guard:
        return check_locks.setdefault(check_id, threading.Lock())



def email_recipients_from_text(value):
    return list(dict.fromkeys(address for _, address in getaddresses([value or ""]) if re.fullmatch(r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+", address)))


def send_email(subject, body, recipients):
    recipients = list(dict.fromkeys(recipients))
    if not recipients:
        return False, "Keine gültigen E-Mail-Empfänger konfiguriert."
    host = setting("smtp_host").strip()
    sender = setting("smtp_sender").strip()
    if not host or not sender:
        return False, "SMTP-Server und Absenderadresse müssen in den Einstellungen hinterlegt sein."
    try:
        port = int(setting("smtp_port", "587") or 587)
        security = setting("smtp_security", "starttls")
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = sender
        message["To"] = ", ".join(recipients)
        message.set_content(body)
        server = smtplib.SMTP_SSL(host, port, timeout=15, context=ssl.create_default_context()) if security == "ssl" else smtplib.SMTP(host, port, timeout=15)
        with server:
            server.ehlo()
            if security == "starttls":
                server.starttls(context=ssl.create_default_context())
                server.ehlo()
            username = setting("smtp_username").strip()
            password = decrypt_snmp_secret(setting("smtp_password_encrypted")) if setting("smtp_password_encrypted") else ""
            if username:
                server.login(username, password)
            server.send_message(message)
        return True, f"E-Mail an {len(recipients)} Empfänger versendet."
    except Exception as exc:
        app.logger.warning("E-Mail-Versand fehlgeschlagen: %s", exc)
        return False, str(exc)[:240]


def notify_check_by_email(check, subject, body):
    if not check["email_enabled"]:
        return
    recipients = email_recipients_from_text(setting("email_central_recipient")) + email_recipients_from_text(check["email_recipients"])
    if not recipients:
        app.logger.warning("E-Mail für Prüfung %s aktiviert, aber keine Empfänger konfiguriert", check["id"])
        return
    ok, detail = send_email(subject, body, recipients)
    if not ok:
        app.logger.warning("E-Mail für Prüfung %s fehlgeschlagen: %s", check["id"], detail)


def execute_and_record_check(conn, check):
    """Führt eine Prüfung aus und aktualisiert Status, Ereignisse und Telegram-Alarme."""
    ok, message, ping_avg_ms, ping_max_ms, ping_count = run_check(check)
    previous = check["last_status"]
    failures = 0 if ok else check["failures"] + 1
    status = "online" if ok else ("offline" if failures >= check["failure_threshold"] else "warning")
    incident = check["incident_since"]
    previous_incident = incident
    if not ok and failures >= check["failure_threshold"] and not incident:
        incident = now()
    if ok:
        incident = ""
    checked_at = now()
    conn.execute("""UPDATE checks SET last_status=?,last_message=?,last_checked=?,failures=?,incident_since=?,
                 ping_avg_ms=?,ping_max_ms=?,ping_count=? WHERE id=?""",
                 (status, message, checked_at, failures, incident, ping_avg_ms, ping_max_ms, ping_count, check["id"]))
    conn.execute("""INSERT INTO activity_log(check_id,check_type,site_name,device_name,check_name,state,message,created_at)
                    VALUES(?,?,?,?,?,?,?,?)""",
                 (check["id"], check["check_type"], check["site_name"], check["device_name"],
                  check["name"], status, message, checked_at))
    conn.execute("DELETE FROM activity_log WHERE id NOT IN (SELECT id FROM activity_log ORDER BY id DESC LIMIT 500)")
    if status == "offline" and previous != "offline":
        text = "\n".join(["🚨 STÖRUNG", f"Standort: {check['site_name']}", f"Gerät: {check['device_name']}", f"Prüfung: {check['name']}", f"Status: {message}", f"Seit: {incident}"])
        notify_check_by_email(check, "[Network Monitor] STÖRUNG: " + check["name"], text)
        mid = telegram_send(text, [[{"text": "✓ Gesehen", "callback_data": f"ack:{check['id']}"},
                                    {"text": "Jetzt prüfen", "callback_data": f"check:{check['id']}"}]])
        conn.execute("UPDATE checks SET alert_message_id=? WHERE id=?", (mid, check["id"]))
        conn.execute("INSERT INTO events(check_id,device_name,check_name,state,message,created_at,check_type) VALUES(?,?,?,?,?,?,?)",
                     (check["id"], check["device_name"], check["name"], "offline", message, checked_at, check["check_type"]))
    elif ok and previous == "offline":
        text = "\n".join(["✅ ENTWARNUNG", f"Standort: {check['site_name']}", f"Gerät: {check['device_name']}", f"Prüfung: {check['name']}", "Wieder erreichbar.", f"Ausfall seit: {previous_incident or 'unbekannt'}"])
        telegram_send(text)
        notify_check_by_email(check, "[Network Monitor] ENTWARNUNG: " + check["name"], text)
        conn.execute("INSERT INTO events(check_id,device_name,check_name,state,message,created_at,check_type) VALUES(?,?,?,?,?,?,?)",
                     (check["id"], check["device_name"], check["name"], "online", message, checked_at, check["check_type"]))
    conn.commit()
    return status, message


def monitor_tick():
    # Wartungsmodus pausiert sämtliche automatischen Prüfungen, ohne deren
    # individuelle enabled-Flags zu verändern.
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        maintenance = conn.execute("SELECT value FROM settings WHERE key='maintenance_mode'").fetchone()
        if maintenance and maintenance["value"] == "1":
            return
        checks = conn.execute("""SELECT c.*,d.name AS device_name,d.address AS device_address,s.name AS site_name,m.username AS api_username,m.password_encrypted AS api_password_encrypted,m.port AS api_port,m.use_tls AS api_use_tls
          FROM checks c JOIN devices d ON d.id=c.device_id JOIN sites s ON s.id=d.site_id LEFT JOIN mikrotik_api_credentials m ON m.device_id=d.id
          WHERE c.enabled=1""").fetchall()
        for check in checks:
            if check["last_checked"]:
                try:
                    elapsed = (datetime.now(timezone.utc) - datetime.fromisoformat(check["last_checked"])).total_seconds()
                    if elapsed < check["interval_seconds"]:
                        continue
                except ValueError:
                    pass
            lock = check_lock(check["id"])
            if not lock.acquire(blocking=False):
                continue
            try:
                # Aktuellen Datensatz nach Lock-Erwerb erneut lesen: ein manueller Lauf
                # könnte zwischenzeitlich bereits abgeschlossen sein.
                maintenance = conn.execute("SELECT value FROM settings WHERE key='maintenance_mode'").fetchone()
                if maintenance and maintenance["value"] == "1":
                    continue
                fresh = conn.execute("""SELECT c.*,d.name AS device_name,d.address AS device_address,s.name AS site_name,
                         m.username AS api_username,m.password_encrypted AS api_password_encrypted,m.port AS api_port,m.use_tls AS api_use_tls
                  FROM checks c JOIN devices d ON d.id=c.device_id JOIN sites s ON s.id=d.site_id LEFT JOIN mikrotik_api_credentials m ON m.device_id=d.id
                  WHERE c.id=? AND c.enabled=1""", (check["id"],)).fetchone()
                if not fresh:
                    continue
                if fresh["last_checked"]:
                    try:
                        elapsed = (datetime.now(timezone.utc) - datetime.fromisoformat(fresh["last_checked"])).total_seconds()
                        if elapsed < fresh["interval_seconds"]:
                            continue
                    except ValueError:
                        pass
                execute_and_record_check(conn, fresh)
            except Exception:
                app.logger.exception("Monitoring check %s failed", check["id"])
            finally:
                lock.release()
    finally:
        conn.close()


def telegram_poll():
    global telegram_offset
    token = setting_from_worker("telegram_token")
    if not token:
        return
    try:
        data = requests.get(f"https://api.telegram.org/bot{token}/getUpdates",
                            params={"timeout": 1, "offset": telegram_offset, "allowed_updates": '["callback_query"]'},
                            timeout=4).json()
        for update in data.get("result", []):
            telegram_offset = update["update_id"] + 1
            callback = update.get("callback_query", {})
            user_id = str(callback.get("from", {}).get("id", ""))
            allowed = [x.strip() for x in setting_from_worker("telegram_allowed_users").split(",") if x.strip()]
            action = callback.get("data", "")
            if user_id in allowed and ":" in action:
                kind, raw_id = action.split(":", 1)
                if raw_id.isdigit() and kind in ("ack", "check"):
                    if kind == "check":
                        if setting_from_worker("maintenance_mode") == "1":
                            requests.post(f"https://api.telegram.org/bot{token}/answerCallbackQuery",
                                          json={"callback_query_id": callback.get("id"), "text": "Wartungsmodus aktiv: Prüfungen sind pausiert."}, timeout=5)
                            continue
                        conn = sqlite3.connect(DB_PATH)
                        conn.row_factory = sqlite3.Row
                        row = conn.execute("SELECT c.*,d.address AS device_address FROM checks c JOIN devices d ON d.id=c.device_id WHERE c.id=? AND c.enabled=1", (int(raw_id),)).fetchone()
                        if row:
                            ok, msg = run_check(row)
                            requests.post(f"https://api.telegram.org/bot{token}/answerCallbackQuery",
                                          json={"callback_query_id": callback.get("id"), "text": ("OK: " if ok else "Problem: ") + msg}, timeout=5)
                        else:
                            requests.post(f"https://api.telegram.org/bot{token}/answerCallbackQuery",
                                          json={"callback_query_id": callback.get("id"), "text": "Prüfung ist deaktiviert oder nicht vorhanden."}, timeout=5)
                        conn.close()
                    else:
                        requests.post(f"https://api.telegram.org/bot{token}/answerCallbackQuery",
                                      json={"callback_query_id": callback.get("id"), "text": "Alarm als gesehen markiert."}, timeout=5)
            else:
                requests.post(f"https://api.telegram.org/bot{token}/answerCallbackQuery",
                              json={"callback_query_id": callback.get("id"), "text": "Nicht autorisiert."}, timeout=5)
    except Exception:
        app.logger.debug("Telegram polling unavailable", exc_info=True)


def setting_from_worker(key):
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    conn.close()
    return row[0] if row else ""


def dashboard_data():
    rows = db().execute("""SELECT s.id site_id,s.name site_name,s.sort_order site_order,d.id device_id,d.name device_name,d.sort_order device_order,d.address,d.device_type,
       c.id check_id,c.name check_name,c.check_type,c.last_status,c.last_message,c.last_checked,c.enabled,
       c.ping_avg_ms,c.ping_max_ms,c.ping_count
       FROM sites s LEFT JOIN devices d ON d.site_id=s.id LEFT JOIN checks c ON c.device_id=d.id
       ORDER BY s.sort_order,s.id,d.sort_order,d.id,c.name""").fetchall()
    return rows


@app.route("/")
@logged_in
def index():
    rows = dashboard_data()
    counts = {"online": 0, "offline": 0, "warning": 0, "unknown": 0}
    for r in rows:
        if r["check_id"] and r["enabled"]:
            counts[r["last_status"] if r["last_status"] in counts else "unknown"] += 1
    site_device_counts = {r["id"]: r["n"] for r in db().execute("SELECT site_id id, COUNT(*) n FROM devices GROUP BY site_id")}
    device_check_counts = {r["id"]: r["n"] for r in db().execute("SELECT device_id id, COUNT(*) n FROM checks GROUP BY device_id")}
    activities = db().execute("SELECT * FROM activity_log ORDER BY id DESC LIMIT 25").fetchall()
    sites = db().execute("SELECT id,name FROM sites ORDER BY name").fetchall()
    return render_template("index.html", rows=rows, counts=counts,
                           site_device_counts=site_device_counts, device_check_counts=device_check_counts,
                           activities=activities, sites=sites)


@app.post("/dashboard/reorder/<kind>/<int:item_id>/<direction>")
@logged_in
def dashboard_reorder(kind, item_id, direction):
    wants_json = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    if direction not in ("up", "down") or kind not in ("site", "device"):
        if wants_json:
            return jsonify(ok=False, message="Ungültige Sortieraktion."), 400
        flash("Ungültige Sortieraktion.", "error")
        return redirect(url_for("index"))
    table = "sites" if kind == "site" else "devices"
    if kind == "site":
        item = db().execute("SELECT id,sort_order FROM sites WHERE id=?", (item_id,)).fetchone()
    else:
        item = db().execute("SELECT id,site_id,sort_order FROM devices WHERE id=?", (item_id,)).fetchone()
    if item is None:
        if wants_json:
            return jsonify(ok=False, message="Eintrag nicht gefunden."), 404
        flash("Eintrag nicht gefunden.", "error")
        return redirect(url_for("index"))
    if kind == "site":
        peers = db().execute("SELECT id,sort_order FROM sites ORDER BY sort_order,id").fetchall()
    else:
        peers = db().execute("SELECT id,sort_order FROM devices WHERE site_id=? ORDER BY sort_order,id", (item["site_id"],)).fetchall()
    ids = [row["id"] for row in peers]
    position = ids.index(item_id)
    other_position = position + (-1 if direction == "up" else 1)
    if 0 <= other_position < len(ids):
        current_id, other_id = ids[position], ids[other_position]
        current_order, other_order = peers[position]["sort_order"], peers[other_position]["sort_order"]
        db().execute(f"UPDATE {table} SET sort_order=? WHERE id=?", (other_order, current_id))
        db().execute(f"UPDATE {table} SET sort_order=? WHERE id=?", (current_order, other_id))
        db().commit()
    if wants_json:
        return jsonify(ok=True, kind=kind, item_id=item_id, direction=direction)
    return redirect(url_for("index", reorder_mode="1"))


@app.get("/activity-fragment")
@logged_in
def activity_fragment():
    activities = db().execute("SELECT * FROM activity_log ORDER BY id DESC LIMIT 25").fetchall()
    return render_template("_activity_log.html", activities=activities)


@app.route("/setup", methods=["GET", "POST"])
def setup():
    if db().execute("SELECT COUNT(*) n FROM users").fetchone()["n"]:
        return redirect(url_for("login"))
    if request.method == "POST":
        username, password = request.form.get("username", "").strip(), request.form.get("password", "")
        if len(username) < 3 or len(password) < 12:
            flash("Benutzername mindestens 3 Zeichen, Passwort mindestens 12 Zeichen.", "error")
        else:
            db().execute("INSERT INTO users(username,password_hash,created_at) VALUES(?,?,?)",
                         (username, generate_password_hash(password), now()))
            db().commit()
            flash("Administratorkonto erstellt. Bitte anmelden.", "success")
            return redirect(url_for("login"))
    return render_template("setup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    client = (request.headers.get("X-Forwarded-For", "").split(",")[-1].strip() or request.remote_addr or "unknown")
    current = time.monotonic()
    with login_attempts_lock:
        for address, stamps in list(login_attempts.items()):
            fresh = [stamp for stamp in stamps if current - stamp < LOGIN_WINDOW_SECONDS]
            if fresh:
                login_attempts[address] = fresh
            else:
                login_attempts.pop(address, None)
        attempts = login_attempts.setdefault(client, [])
        blocked = len(attempts) >= LOGIN_MAX_ATTEMPTS
        if len(login_attempts) > 10000:
            oldest = next(iter(login_attempts))
            if oldest != client:
                login_attempts.pop(oldest, None)
    if request.method == "POST":
        if blocked:
            app.logger.warning("Login rate limit reached for %s", client)
            flash("Zu viele fehlgeschlagene Anmeldeversuche. Bitte 15 Minuten warten.", "error")
            return render_template("login.html"), 429
        row = db().execute("SELECT * FROM users WHERE username=?", (request.form.get("username", ""),)).fetchone()
        if row and check_password_hash(row["password_hash"], request.form.get("password", "")):
            with login_attempts_lock:
                login_attempts.pop(client, None)
            session.clear()
            session["user_id"] = row["id"]
            session["username"] = row["username"]
            session.permanent = True
            return redirect(url_for("index"))
        with login_attempts_lock:
            login_attempts.setdefault(client, []).append(current)
        app.logger.warning("Failed login attempt from %s", client)
        flash("Anmeldung fehlgeschlagen.", "error")
    return render_template("login.html")


@app.post("/logout")
@logged_in
def logout():
    session.clear()
    return redirect(url_for("login"))



def ssh_setup_fingerprint(host, port):
    """Liest nur den SSH-Hostkey; es findet noch keine Anmeldung statt."""
    sock = socket.create_connection((host, port), timeout=7)
    transport = paramiko.Transport(sock)
    try:
        transport.get_security_options().key_types = ("ssh-ed25519",)
        transport.get_security_options().key_types = ("ssh-ed25519",)
        transport.start_client(timeout=7)
        key = transport.get_remote_server_key()
        digest = base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode("ascii").rstrip("=")
        return key, "SHA256:" + digest
    finally:
        transport.close()


def ssh_setup_transport(host, port, expected_fingerprint, username, password=None, pkey=None):
    sock = socket.create_connection((host, port), timeout=7)
    transport = paramiko.Transport(sock)
    transport.banner_timeout = 7
    transport.auth_timeout = 10
    transport.set_keepalive(15)
    try:
        transport.start_client(timeout=7)
        key = transport.get_remote_server_key()
        digest = base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode("ascii").rstrip("=")
        actual = "SHA256:" + digest
        if not secrets.compare_digest(actual, expected_fingerprint):
            raise ValueError("Der SSH-Fingerabdruck hat sich geändert. Bitte erneut prüfen.")
        if password is not None:
            transport.auth_password(username, password, fallback=False)
        else:
            transport.auth_publickey(username, pkey)
        if not transport.is_authenticated():
            raise ValueError("SSH-Anmeldung fehlgeschlagen.")
        return transport
    except Exception:
        transport.close()
        raise


def ssh_setup_command(transport, command, password=None):
    channel = transport.open_session(timeout=10)
    channel.settimeout(15)
    channel.exec_command(command)
    if password is not None:
        channel.sendall(password.encode("utf-8") + b"\n")
        channel.shutdown_write()
    stdout = bytearray()
    stderr = bytearray()
    while not channel.exit_status_ready():
        if channel.recv_ready():
            stdout.extend(channel.recv(4096))
        if channel.recv_stderr_ready():
            stderr.extend(channel.recv_stderr(4096))
    while channel.recv_ready():
        stdout.extend(channel.recv(4096))
    while channel.recv_stderr_ready():
        stderr.extend(channel.recv_stderr(4096))
    status = channel.recv_exit_status()
    channel.close()
    return status, stdout.decode("utf-8", "replace").strip(), stderr.decode("utf-8", "replace").strip()


def save_verified_host_key(host, port, expected_fingerprint):
    """Speichert nur den zuvor per Fingerprint bestätigten SSH-Hostkey für Prüfungen."""
    key, actual_fingerprint = ssh_setup_fingerprint(host, port)
    if not secrets.compare_digest(actual_fingerprint, expected_fingerprint):
        raise ValueError("Der SSH-Fingerabdruck hat sich vor dem Speichern geändert.")
    known_hosts = Path("/var/lib/network-monitor/.ssh/known_hosts")
    known_hosts.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(known_hosts.parent, 0o700)
    host_token = host if int(port) == 22 else f"[{host}]:{int(port)}"
    entry = f"{host_token} {key.get_name()} {base64.b64encode(key.asbytes()).decode('ascii')}\n"
    known_hosts.touch(mode=0o600, exist_ok=True)
    os.chmod(known_hosts, 0o600)
    with known_hosts.open("a+", encoding="utf-8") as handle:
        handle.seek(0)
        existing = {line.rstrip("\n") for line in handle}
        if entry.rstrip("\n") not in existing:
            handle.seek(0, os.SEEK_END)
            handle.write(entry)


def ensure_monitor_key():
    ssh_dir = Path("/var/lib/network-monitor/.ssh")
    ssh_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(ssh_dir, 0o700)
    private_key = ssh_dir / "id_ed25519"
    public_key = ssh_dir / "id_ed25519.pub"
    if not private_key.exists():
        result = subprocess.run(
            ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(private_key)],
            capture_output=True, text=True, timeout=15, check=False,
        )
        if result.returncode:
            raise RuntimeError("Der Monitoring-SSH-Schlüssel konnte nicht erstellt werden.")
        os.chmod(private_key, 0o600)
        os.chmod(public_key, 0o644)
    key_line = public_key.read_text(encoding="utf-8").strip()
    if not key_line.startswith("ssh-ed25519 ") or "\n" in key_line:
        raise RuntimeError("Der lokale SSH-Public-Key ist ungültig.")
    return private_key, key_line


@app.route("/ssh-setup", methods=["GET", "POST"])
@logged_in
def ssh_setup():
    if request.method == "GET":
        return render_template("ssh_setup.html")
    stage = request.form.get("stage", "fingerprint")
    host = request.form.get("host", "").strip()
    admin_user = request.form.get("admin_user", "").strip()
    try:
        port = int(request.form.get("port", "22"))
    except ValueError:
        port = 0
    if (not host or len(host) > 253 or not re.fullmatch(r"[A-Za-z0-9._:-]+", host)
            or not admin_user or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,31}", admin_user)
            or not 1 <= port <= 65535):
        flash("Bitte Host, Port und einen gültigen Admin-Benutzernamen prüfen.", "error")
        return render_template("ssh_setup.html", host=host, admin_user=admin_user, port=port), 400

    if stage == "fingerprint":
        try:
            _key, fingerprint = ssh_setup_fingerprint(host, port)
            return render_template("ssh_setup.html", stage="confirm", host=host, admin_user=admin_user,
                                   port=port, fingerprint=fingerprint)
        except Exception:
            app.logger.info("SSH-Fingerabdruck konnte nicht gelesen werden für %s:%s", host, port, exc_info=True)
            flash("SSH-Verbindung oder Hostkey-Abfrage fehlgeschlagen. Host, Port und SSH-Dienst prüfen.", "error")
            return render_template("ssh_setup.html", host=host, admin_user=admin_user, port=port), 400

    if stage != "provision":
        flash("Ungültiger Einrichtungsschritt.", "error")
        return redirect(url_for("ssh_setup"))

    # Admin credentials must never be submitted over plain HTTP from a remote client.
    try:
        loopback_client = ipaddress.ip_address(request.remote_addr or "").is_loopback
    except ValueError:
        loopback_client = False
    if not request.is_secure and not loopback_client and not app.config["SESSION_COOKIE_SECURE"]:
        flash("Aus Sicherheitsgründen ist die Passworteingabe nur über HTTPS oder einen lokalen SSH-Tunnel erlaubt.", "error")
        return render_template("ssh_setup.html", stage="confirm", host=host, admin_user=admin_user,
                               port=port, fingerprint=request.form.get("fingerprint", "")), 400

    fingerprint = request.form.get("fingerprint", "").strip()
    password = request.form.get("admin_password", "")
    if not fingerprint.startswith("SHA256:") or not password or len(password) > 1024 or "\n" in password or "\r" in password:
        flash("Bitte Fingerabdruck bestätigen und das Admin-Passwort eingeben.", "error")
        return render_template("ssh_setup.html", stage="confirm", host=host, admin_user=admin_user,
                               port=port, fingerprint=fingerprint), 400

    transport = None
    try:
        transport = ssh_setup_transport(host, port, fingerprint, admin_user, password=password)
        code, out, err = ssh_setup_command(transport, "sudo -n true")
        if code != 0:
            # Passwort wird ausschließlich über stdin an sudo übergeben, niemals als Argument.
            private_key, public_key = ensure_monitor_key()
            script = (
                "set -eu\n"
                "id monitor >/dev/null 2>&1 || useradd --create-home --shell /bin/bash monitor\n"
                "install -d -o monitor -g monitor -m 700 /home/monitor/.ssh\n"
                "touch /home/monitor/.ssh/authorized_keys\n"
                "chmod 600 /home/monitor/.ssh/authorized_keys\n"
                f"grep -qxF {shlex.quote(public_key)} /home/monitor/.ssh/authorized_keys || "
                f"printf '%s\n' {shlex.quote(public_key)} >> /home/monitor/.ssh/authorized_keys\n"
                "chown monitor:monitor /home/monitor/.ssh/authorized_keys\n"
                "chmod 700 /home/monitor/.ssh\n"
            )
            sudo_command = "sudo -S -p '' sh -c " + shlex.quote(script)
            code, out, err = ssh_setup_command(transport, sudo_command, password=password)
            if code != 0:
                raise RuntimeError("Einrichtung mit sudo fehlgeschlagen. Prüfe das Admin-Passwort und die sudo-Rechte.")
        else:
            # Auch wenn sudo ohne Passwort funktioniert, wird das Konto idempotent eingerichtet.
            private_key, public_key = ensure_monitor_key()
            script = (
                "set -eu\n"
                "id monitor >/dev/null 2>&1 || useradd --create-home --shell /bin/bash monitor\n"
                "install -d -o monitor -g monitor -m 700 /home/monitor/.ssh\n"
                "touch /home/monitor/.ssh/authorized_keys\n"
                "chmod 600 /home/monitor/.ssh/authorized_keys\n"
                f"grep -qxF {shlex.quote(public_key)} /home/monitor/.ssh/authorized_keys || "
                f"printf '%s\n' {shlex.quote(public_key)} >> /home/monitor/.ssh/authorized_keys\n"
                "chown monitor:monitor /home/monitor/.ssh/authorized_keys\n"
                "chmod 700 /home/monitor/.ssh\n"
            )
            code, out, err = ssh_setup_command(transport, "sudo sh -c " + shlex.quote(script))
            if code != 0:
                raise RuntimeError("Einrichtung mit sudo fehlgeschlagen. Prüfe die sudo-Rechte.")
        transport.close()
        transport = None

        pkey = paramiko.Ed25519Key.from_private_key_file(str(private_key))
        verify = ssh_setup_transport(host, port, fingerprint, "monitor", pkey=pkey)
        try:
            code, out, err = ssh_setup_command(verify, "systemctl show ssh.service --property=ActiveState --value")
            if code != 0:
                raise RuntimeError("Schlüsselanmeldung funktioniert, aber systemctl konnte ssh.service nicht abfragen.")
            save_verified_host_key(host, port, fingerprint)
            flash("SSH-Einrichtung erfolgreich: monitor-Anmeldung per Schlüssel funktioniert. Ergebnis: " + (out or "keine Statusausgabe"), "success")
        finally:
            verify.close()
        return render_template("ssh_setup.html", success=True, host=host, admin_user=admin_user,
                               port=port, fingerprint=fingerprint, ssh_user="monitor")
    except Exception as exc:
        app.logger.info("SSH-Einrichtung fehlgeschlagen für %s:%s (%s)", host, port, type(exc).__name__)
        flash(str(exc) if isinstance(exc, (ValueError, RuntimeError)) else
              "SSH-Einrichtung fehlgeschlagen. Zugang, Fingerabdruck und sudo-Rechte prüfen.", "error")
        return render_template("ssh_setup.html", stage="confirm", host=host, admin_user=admin_user,
                               port=port, fingerprint=fingerprint), 400
    finally:
        if transport is not None:
            transport.close()


@app.route("/sites/new", methods=["GET", "POST"])
@logged_in
def site_new():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if name:
            next_order = db().execute("SELECT COALESCE(MAX(sort_order),-1)+1 FROM sites").fetchone()[0]
            cur = db().execute("INSERT INTO sites(name,description,sort_order) VALUES(?,?,?)", (name, request.form.get("description", ""), next_order))
            db().commit()
            return redirect(url_for("index") if request.form.get("save_action") == "save_back" else url_for("site_edit", site_id=cur.lastrowid))
    return render_template("site_form.html")


@app.route("/sites/<int:site_id>/edit", methods=["GET", "POST"])
@logged_in
def site_edit(site_id):
    site = db().execute("SELECT * FROM sites WHERE id=?", (site_id,)).fetchone()
    if site is None:
        flash("Standort nicht gefunden.", "error")
        return redirect(url_for("index"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            flash("Bitte einen Standortnamen eingeben.", "error")
        else:
            db().execute("UPDATE sites SET name=?, description=? WHERE id=?",
                         (name, request.form.get("description", "").strip(), site_id))
            db().commit()
            flash("Standort wurde aktualisiert.", "success")
            return redirect(url_for("index") if request.form.get("save_action") == "save_back" else url_for("site_edit", site_id=site_id))
    return render_template("site_form.html", site=site, editing=True)


@app.post("/sites/<int:site_id>/delete")
@logged_in
def site_delete(site_id):
    children = db().execute("SELECT COUNT(*) FROM devices WHERE site_id=?", (site_id,)).fetchone()[0]
    if children:
        flash("Standort kann nicht gelöscht werden: Es sind noch Geräte vorhanden.", "error")
    else:
        cur = db().execute("DELETE FROM sites WHERE id=?", (site_id,))
        db().commit()
        flash("Standort wurde gelöscht." if cur.rowcount else "Standort nicht gefunden.", "success" if cur.rowcount else "error")
    return redirect(url_for("index"))


def save_mikrotik_api_profile(device_id, form):
    requested_username = form.get('api_username', '').strip()
    password = form.get('api_password', '')
    old = db().execute('SELECT * FROM mikrotik_api_credentials WHERE device_id=?', (device_id,)).fetchone()
    if not requested_username and not password and not old:
        return None
    username = requested_username or (old['username'] if old else 'monitoring')
    try:
        port = int(form.get('api_port', 8728))
        if not 1 <= port <= 65535: raise ValueError()
    except ValueError: return 'Ungültiger MikroTik-API-Port.'
    encrypted = encrypt_snmp_secret(password) if password else (old['password_encrypted'] if old else encrypt_snmp_secret(''))
    db().execute('''INSERT INTO mikrotik_api_credentials(device_id,username,password_encrypted,port,use_tls) VALUES(?,?,?,?,?) ON CONFLICT(device_id) DO UPDATE SET username=excluded.username,password_encrypted=excluded.password_encrypted,port=excluded.port,use_tls=excluded.use_tls''', (device_id, username, encrypted, port, 1 if form.get('api_use_tls') else 0))
    return None

def save_device_snmp_profile(device_id, form):
    """Speichert SNMPv3-Zugangsdaten zentral am Gerät."""
    username = form.get("snmp_username", "").strip()
    auth_password = form.get("snmp_auth_password", "")
    priv_password = form.get("snmp_priv_password", "")
    protocol = form.get("snmp_auth_protocol", "SHA1").strip() or "SHA1"
    if not username and not auth_password and not priv_password:
        return None
    if not username:
        return "Für SNMPv3 bitte einen Benutzernamen angeben."
    if protocol not in ("MD5", "SHA1", "SHA224", "SHA256", "SHA384", "SHA512"):
        return "Ungültiges SNMPv3-Authentifizierungsverfahren."
    existing = db().execute("SELECT * FROM snmp_device_credentials WHERE device_id=?", (device_id,)).fetchone() if device_id else None
    if existing:
        if (auth_password and len(auth_password) < 8) or (priv_password and len(priv_password) < 8):
            return "SNMPv3-Passwörter müssen mindestens 8 Zeichen haben."
        auth_enc = encrypt_snmp_secret(auth_password) if auth_password else existing["auth_encrypted"]
        priv_enc = encrypt_snmp_secret(priv_password) if priv_password else existing["priv_encrypted"]
    else:
        if len(auth_password) < 8 or len(priv_password) < 8:
            return "Für neue SNMPv3-Zugangsdaten bitte beide Passwörter mit mindestens 8 Zeichen eingeben."
        auth_enc = encrypt_snmp_secret(auth_password)
        priv_enc = encrypt_snmp_secret(priv_password)
    if device_id:
        db().execute("""INSERT INTO snmp_device_credentials(device_id,username,auth_encrypted,priv_encrypted,auth_protocol)
            VALUES(?,?,?,?,?) ON CONFLICT(device_id) DO UPDATE SET username=excluded.username,
            auth_encrypted=excluded.auth_encrypted,priv_encrypted=excluded.priv_encrypted,auth_protocol=excluded.auth_protocol""",
            (device_id, username, auth_enc, priv_enc, protocol))
        db().execute("""UPDATE checks SET snmp_username=?,snmp_auth_encrypted=?,snmp_priv_encrypted=?,snmp_auth_protocol=?
            WHERE device_id=? AND check_type='snmp'""", (username, auth_enc, priv_enc, protocol, device_id))
    return None


@app.route("/devices/new", methods=["GET", "POST"])
@logged_in
def device_new():
    sites = db().execute("SELECT * FROM sites ORDER BY name").fetchall()
    if request.method == "POST":
        snmp_error = save_device_snmp_profile(None, request.form)
        if snmp_error:
            flash(snmp_error, "error")
        else:
            next_order = db().execute("SELECT COALESCE(MAX(sort_order),-1)+1 FROM devices WHERE site_id=?", (request.form["site_id"],)).fetchone()[0]
            cur = db().execute("INSERT INTO devices(site_id,name,address,device_type,notes,sort_order) VALUES(?,?,?,?,?,?)",
                         (request.form["site_id"], request.form["name"].strip(), request.form["address"].strip(),
                          request.form.get("device_type", "other"), request.form.get("notes", ""), next_order))
            device_id = cur.lastrowid
            if request.form.get("create_ping_check") == "1":
                db().execute("""INSERT INTO checks(device_id,name,check_type,target,interval_seconds,failure_threshold)
                    VALUES(?, 'Ping', 'ping', ?, 300, 3)""", (device_id, request.form["address"].strip()))
            db().commit()
            if request.form.get("snmp_username", "").strip():
                save_device_snmp_profile(device_id, request.form)
            api_error = save_mikrotik_api_profile(device_id, request.form)
            db().commit()
            return redirect(url_for("index") if request.form.get("save_action") == "save_back" else url_for("device_edit", device_id=device_id))
    selected_site_id = request.args.get("site_id", type=int)
    if selected_site_id not in {site["id"] for site in sites}:
        selected_site_id = sites[0]["id"] if sites else None
    return render_template("device_form.html", sites=sites, selected_site_id=selected_site_id, snmp_profile=None, api_profile=None)


@app.route("/devices/<int:device_id>/edit", methods=["GET", "POST"])
@logged_in
def device_edit(device_id):
    device = db().execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    if device is None:
        flash("Gerät nicht gefunden.", "error")
        return redirect(url_for("index"))
    sites = db().execute("SELECT * FROM sites ORDER BY name").fetchall()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        address = request.form.get("address", "").strip()
        site_id = request.form.get("site_id", type=int)
        device_type = request.form.get("device_type", "other")
        valid_site = db().execute("SELECT id FROM sites WHERE id=?", (site_id,)).fetchone() if site_id else None
        if not name or not address or not valid_site:
            flash("Bitte Name, Adresse und einen gültigen Standort angeben.", "error")
        elif device_type not in ("router", "switch", "server", "virtual_machine", "printer", "access_point", "camera", "other"):
            flash("Ungültiger Gerätetyp.", "error")
        else:
            snmp_error = save_device_snmp_profile(device_id, request.form)
            api_error = save_mikrotik_api_profile(device_id, request.form)
            if snmp_error or api_error:
                flash(snmp_error or api_error, "error")
            else:
                db().execute("UPDATE devices SET site_id=?,name=?,address=?,device_type=?,notes=? WHERE id=?",
                             (site_id, name, address, device_type, request.form.get("notes", "").strip(), device_id))
                db().commit()
                flash("Gerät wurde aktualisiert.", "success")
                return redirect(url_for("index") if request.form.get("save_action") == "save_back" else url_for("device_edit", device_id=device_id))
    snmp_profile = db().execute("SELECT username,auth_protocol FROM snmp_device_credentials WHERE device_id=?", (device_id,)).fetchone()
    api_profile = db().execute("SELECT username,port,use_tls FROM mikrotik_api_credentials WHERE device_id=?", (device_id,)).fetchone()
    return render_template("device_form.html", sites=sites, device=device, editing=True, snmp_profile=snmp_profile, api_profile=api_profile)




@app.post("/devices/<int:device_id>/move")
@logged_in
def device_move(device_id):
    device = db().execute("SELECT id,site_id,name FROM devices WHERE id=?", (device_id,)).fetchone()
    site_id = request.form.get("site_id", type=int)
    site = db().execute("SELECT id,name FROM sites WHERE id=?", (site_id,)).fetchone() if site_id else None
    if device is None:
        flash("Gerät nicht gefunden.", "error")
    elif site is None:
        flash("Bitte einen gültigen Zielstandort auswählen.", "error")
    elif device["site_id"] == site_id:
        flash("Das Gerät befindet sich bereits an diesem Standort.", "info")
    else:
        db().execute("UPDATE devices SET site_id=? WHERE id=?", (site_id, device_id))
        db().commit()
        flash(f"Gerät „{device['name']}“ wurde nach „{site['name']}“ verschoben.", "success")
    return redirect(url_for("index"))


@app.post("/devices/<int:device_id>/mikrotik-api-test")
@logged_in
def mikrotik_api_test(device_id):
    device = db().execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    profile = db().execute("SELECT * FROM mikrotik_api_credentials WHERE device_id=?", (device_id,)).fetchone()
    if not device or not profile: return jsonify({"ok": False, "message": "Gerät oder API-Zugangsdaten fehlen."}), 404
    try:
        peers = fetch_mikrotik_wireless_peers(device["address"], profile["username"], decrypt_snmp_secret(profile["password_encrypted"]), profile["port"], bool(profile["use_tls"]))
        return jsonify({"ok": True, "message": "API-Verbindung erfolgreich; " + str(len(peers)) + " WLAN-Gegenstelle(n) gefunden.", "peers": peers})
    except Exception as exc:
        app.logger.warning("MikroTik API test failed for device %s: %s", device_id, exc)
        return jsonify({"ok": False, "message": "Verbindung fehlgeschlagen: " + str(exc)[:220]}), 400

@app.get("/api/devices/<int:device_id>/mikrotik-peers")
@logged_in
def mikrotik_peers(device_id):
    device = db().execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    profile = db().execute("SELECT * FROM mikrotik_api_credentials WHERE device_id=?", (device_id,)).fetchone()
    if not device or not profile: return jsonify({"ok": False, "message": "Keine API-Zugangsdaten hinterlegt.", "peers": []}), 404
    try:
        peers = fetch_mikrotik_wireless_peers(device["address"], profile["username"], decrypt_snmp_secret(profile["password_encrypted"]), profile["port"], bool(profile["use_tls"]))
        return jsonify({"ok": True, "peers": peers})
    except Exception as exc: return jsonify({"ok": False, "message": str(exc)[:220], "peers": []}), 400
@app.route("/devices/<int:device_id>/snmp-discovery", methods=["GET", "POST"])
@logged_in
def device_snmp_discovery(device_id):
    device = db().execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
    if device is None:
        flash("Gerät nicht gefunden.", "error")
        return redirect(url_for("index"))
    profile = db().execute("SELECT * FROM snmp_device_credentials WHERE device_id=?", (device_id,)).fetchone()
    if profile is None:
        flash("Für dieses Gerät sind noch keine SNMPv3-Zugangsdaten hinterlegt. Bitte zuerst die Geräteeinstellungen bearbeiten.", "error")
        return redirect(url_for("device_edit", device_id=device_id))
    sensors = None
    if request.method == "POST" and request.form.get("action") == "scan":
        try:
            sensors = discover_mikrotik_sensors(device, profile)
            flash(f"{len(sensors)} MikroTik-Sensoren gefunden.", "success")
        except Exception as exc:
            flash(f"Sensorerkennung fehlgeschlagen: {str(exc)[:240]}", "error")
    elif request.method == "POST" and request.form.get("action") == "create":
        indexes = request.form.getlist("selected_sensor")
        try:
            interval = max(10, min(86400, int(request.form.get("interval_seconds", 300))))
        except (TypeError, ValueError):
            interval = 300
        created = 0
        for index in indexes:
            if not index.isdigit():
                continue
            name = request.form.get(f"sensor_name_{index}", "").strip()
            oid = request.form.get(f"sensor_oid_{index}", "").strip()
            unit = request.form.get(f"sensor_unit_{index}", "").strip()
            operator = request.form.get(f"sensor_threshold_operator_{index}", "").strip()
            raw_threshold = request.form.get(f"sensor_threshold_value_{index}", "").strip()
            try:
                threshold_value = float(raw_threshold) if raw_threshold else None
            except ValueError:
                continue
            if operator not in ("", "<", ">") or (threshold_value is not None and operator not in ("<", ">")):
                continue
            allowed_units = ("°C", "U/min", "dV", "dA", "dW", "Status")
            if (not name or unit not in allowed_units
                    or oid != f"{MIKROTIK_GAUGE_VALUE_BASE}.{index}"
                    or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", oid)):
                continue
            exists = db().execute("SELECT 1 FROM checks WHERE device_id=? AND check_type='snmp' AND target=?", (device_id, oid)).fetchone()
            if exists:
                continue
            default_min = None
            db().execute("""INSERT INTO checks(device_id,name,check_type,target,interval_seconds,failure_threshold,
                snmp_username,snmp_auth_encrypted,snmp_priv_encrypted,snmp_unit,snmp_auth_protocol,snmp_min_value,snmp_threshold_operator,snmp_threshold_value)
                VALUES(?,?, 'snmp', ?, ?,3,?,?,?,?,?,?,?,?)""",
                (device_id, f"MikroTik: {name[:100]}", oid, interval, profile["username"], profile["auth_encrypted"],
                 profile["priv_encrypted"], unit, profile["auth_protocol"] or "SHA1", default_min,
                 operator, threshold_value))
            created += 1
        db().commit()
        flash(f"{created} SNMP-Prüfungen angelegt.", "success" if created else "error")
        return redirect(url_for("device_snmp_discovery", device_id=device_id))
    return render_template("snmp_discovery.html", device=device, sensors=sensors)

@app.post("/devices/<int:device_id>/delete")
@logged_in
def device_delete(device_id):
    children = db().execute("SELECT COUNT(*) FROM checks WHERE device_id=?", (device_id,)).fetchone()[0]
    if children:
        flash("Gerät kann nicht gelöscht werden: Es sind noch Prüfungen vorhanden.", "error")
    else:
        cur = db().execute("DELETE FROM devices WHERE id=?", (device_id,))
        db().commit()
        flash("Gerät wurde gelöscht." if cur.rowcount else "Gerät nicht gefunden.", "success" if cur.rowcount else "error")
    return redirect(url_for("index"))


@app.route("/checks/new", methods=["GET", "POST"])
@logged_in
def check_new():
    devices = db().execute("SELECT d.*,s.name site_name FROM devices d JOIN sites s ON s.id=d.site_id ORDER BY s.name,d.name").fetchall()
    if request.method == "POST":
        kind = request.form.get("check_type")
        name = request.form.get("name", "").strip()
        target = request.form.get("target", "").strip()
        sensor = request.form.get("snmp_sensor", "").strip()
        if kind == "snmp" and sensor in ("jack-voltage", "2pin-voltage", "poe-in-voltage"):
            sensor_index = {"jack-voltage": "7201", "2pin-voltage": "7202", "poe-in-voltage": "7203"}[sensor]
            target = f"1.3.6.1.4.1.14988.1.1.3.100.1.3.{sensor_index}"
            snmp_unit = "V"
            snmp_threshold_operator = request.form.get("snmp_threshold_operator", "<").strip()
            snmp_threshold_value = (request.form.get("rssi_threshold_value", "") if kind == "mikrotik_rssi" else request.form.get("snmp_threshold_value", "")).strip() or "20"
        else:
            snmp_unit = request.form.get("snmp_unit", "").strip()
            snmp_threshold_operator = (request.form.get("rssi_threshold_operator", "") if kind == "mikrotik_rssi" else request.form.get("snmp_threshold_operator", "")).strip()
            snmp_threshold_value = (request.form.get("rssi_threshold_value", "") if kind == "mikrotik_rssi" else request.form.get("snmp_threshold_value", "")).strip()
        device_id = request.form.get("device_id", type=int)
        profile = db().execute("SELECT * FROM snmp_device_credentials WHERE device_id=?", (device_id,)).fetchone() if device_id else None
        snmp_user = profile["username"] if profile else ""
        auth_enc = profile["auth_encrypted"] if profile else ""
        priv_enc = profile["priv_encrypted"] if profile else ""
        snmp_auth_protocol = profile["auth_protocol"] if profile else "SHA1"
        valid_snmp = (kind != "snmp" or (profile is not None
                      and re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", target.lstrip("."))))
        if kind not in ("ping", "systemd", "snmp", "mikrotik_rssi") or not name or not valid_snmp or (kind == "mikrotik_rssi" and not db().execute("SELECT 1 FROM mikrotik_api_credentials WHERE device_id=?", (device_id,)).fetchone()) or (kind in ("systemd", "snmp", "mikrotik_rssi") and not target) or (kind == "mikrotik_rssi" and not db().execute("SELECT 1 FROM mikrotik_api_credentials WHERE device_id=?", (device_id,)).fetchone()):
            flash("Bitte Prüftyp, Name, OID und SNMPv3-Zugangsdaten gültig ausfüllen. Passwörter müssen mindestens 8 Zeichen haben.", "error")
        else:
            if kind == "snmp":
                db().execute("""INSERT INTO snmp_device_credentials(device_id,username,auth_encrypted,priv_encrypted,auth_protocol)
                    VALUES(?,?,?,?,?) ON CONFLICT(device_id) DO UPDATE SET username=excluded.username,
                    auth_encrypted=excluded.auth_encrypted,priv_encrypted=excluded.priv_encrypted,auth_protocol=excluded.auth_protocol""",
                    (device_id, snmp_user, auth_enc, priv_enc, snmp_auth_protocol))
                db().execute("""UPDATE checks SET snmp_username=?,snmp_auth_encrypted=?,snmp_priv_encrypted=?,snmp_auth_protocol=?
                    WHERE device_id=? AND check_type='snmp'""", (snmp_user, auth_enc, priv_enc, snmp_auth_protocol, device_id))
            db().execute("""INSERT INTO checks(device_id,name,check_type,target,ssh_host,ssh_user,ssh_port,interval_seconds,failure_threshold,
                            snmp_username,snmp_auth_encrypted,snmp_priv_encrypted,snmp_unit,snmp_auth_protocol,snmp_min_value,snmp_threshold_operator,snmp_threshold_value,email_enabled,email_recipients)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (device_id, name, kind, target,
               request.form.get("ssh_host", "").strip(), request.form.get("ssh_user", "").strip(),
               int(request.form.get("ssh_port", 22)), max(10, int(request.form.get("interval_seconds", 300))),
               max(1, int(request.form.get("failure_threshold", 3))), snmp_user if kind == "snmp" else "",
               auth_enc if kind == "snmp" else "",
               priv_enc if kind == "snmp" else "",
               snmp_unit if kind == "snmp" else "", snmp_auth_protocol if kind == "snmp" else "SHA1",
               None, snmp_threshold_operator if kind in ("snmp", "mikrotik_rssi") else "",
               (float(snmp_threshold_value) if kind in ("snmp", "mikrotik_rssi") and snmp_threshold_value else None),
               1 if request.form.get("email_enabled") else 0, request.form.get("email_recipients", "").strip()))
            db().commit()
            return redirect(url_for("index") if request.form.get("save_action") == "save_back" else url_for("check_edit", check_id=db().execute("SELECT last_insert_rowid()").fetchone()[0]))
    selected_device_id = request.args.get("device_id", type=int)
    if selected_device_id not in {device["id"] for device in devices}:
        selected_device_id = devices[0]["id"] if devices else None
    profile = db().execute("SELECT username,auth_protocol FROM snmp_device_credentials WHERE device_id=?", (selected_device_id,)).fetchone() if selected_device_id else None
    return render_template("check_form.html", devices=devices, selected_device_id=selected_device_id, snmp_profile=profile)


@app.route("/checks/<int:check_id>/edit", methods=["GET", "POST"])
@logged_in
def check_edit(check_id):
    check = db().execute("SELECT * FROM checks WHERE id=?", (check_id,)).fetchone()
    if check is None:
        flash("Prüfung nicht gefunden.", "error")
        return redirect(url_for("index"))
    devices = db().execute("SELECT d.*,s.name site_name FROM devices d JOIN sites s ON s.id=d.site_id ORDER BY s.name,d.name").fetchall()
    if request.method == "POST":
        kind = request.form.get("check_type")
        name = request.form.get("name", "").strip()
        target = request.form.get("target", "").strip()
        sensor = request.form.get("snmp_sensor", "").strip()
        if kind == "snmp" and sensor in ("jack-voltage", "2pin-voltage", "poe-in-voltage"):
            sensor_index = {"jack-voltage": "7201", "2pin-voltage": "7202", "poe-in-voltage": "7203"}[sensor]
            target = f"1.3.6.1.4.1.14988.1.1.3.100.1.3.{sensor_index}"
            snmp_unit = "V"
            snmp_threshold_operator = request.form.get("snmp_threshold_operator", "<").strip()
            snmp_threshold_value = (request.form.get("rssi_threshold_value", "") if kind == "mikrotik_rssi" else request.form.get("snmp_threshold_value", "")).strip() or "20"
        else:
            snmp_unit = request.form.get("snmp_unit", "").strip()
            snmp_threshold_operator = (request.form.get("rssi_threshold_operator", "") if kind == "mikrotik_rssi" else request.form.get("snmp_threshold_operator", "")).strip()
            snmp_threshold_value = (request.form.get("rssi_threshold_value", "") if kind == "mikrotik_rssi" else request.form.get("snmp_threshold_value", "")).strip()
        device_id = request.form.get("device_id", type=int)
        valid_device = db().execute("SELECT id FROM devices WHERE id=?", (device_id,)).fetchone() if device_id else None
        try:
            ssh_port = int(request.form.get("ssh_port", 22))
            interval = max(10, int(request.form.get("interval_seconds", 300)))
            threshold = max(1, int(request.form.get("failure_threshold", 3)))
        except ValueError:
            ssh_port, interval, threshold = 0, 0, 0
        profile = db().execute("SELECT * FROM snmp_device_credentials WHERE device_id=?", (device_id,)).fetchone() if device_id else None
        same_device = device_id == check["device_id"]
        snmp_user = profile["username"] if profile else ""
        auth_enc = profile["auth_encrypted"] if profile else ""
        priv_enc = profile["priv_encrypted"] if profile else ""
        snmp_auth_protocol = profile["auth_protocol"] if profile else "SHA1"
        valid_snmp = (kind != "snmp" or (profile is not None
                      and re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", target.lstrip("."))))
        if kind not in ("ping", "systemd", "snmp", "mikrotik_rssi") or not name or not valid_device or (kind in ("systemd", "snmp", "mikrotik_rssi") and not target) or not (1 <= ssh_port <= 65535) or not interval or not threshold or not valid_snmp or (kind == "mikrotik_rssi" and not db().execute("SELECT 1 FROM mikrotik_api_credentials WHERE device_id=?", (device_id,)).fetchone()):
            flash("Bitte alle erforderlichen Angaben gültig ausfüllen. SNMPv3-Passwörter müssen mindestens 8 Zeichen haben.", "error")
        else:
            if kind == "snmp":
                db().execute("""INSERT INTO snmp_device_credentials(device_id,username,auth_encrypted,priv_encrypted,auth_protocol)
                    VALUES(?,?,?,?,?) ON CONFLICT(device_id) DO UPDATE SET username=excluded.username,
                    auth_encrypted=excluded.auth_encrypted,priv_encrypted=excluded.priv_encrypted,auth_protocol=excluded.auth_protocol""",
                    (device_id, snmp_user, auth_enc, priv_enc, snmp_auth_protocol))
                db().execute("""UPDATE checks SET snmp_username=?,snmp_auth_encrypted=?,snmp_priv_encrypted=?,snmp_auth_protocol=?
                    WHERE device_id=? AND check_type='snmp'""", (snmp_user, auth_enc, priv_enc, snmp_auth_protocol, device_id))
            db().execute("""UPDATE checks SET device_id=?,name=?,check_type=?,target=?,ssh_host=?,ssh_user=?,ssh_port=?,
                         interval_seconds=?,failure_threshold=?,snmp_username=?,snmp_auth_encrypted=?,snmp_priv_encrypted=?,snmp_unit=?,snmp_auth_protocol=?,snmp_min_value=?,snmp_threshold_operator=?,snmp_threshold_value=?,email_enabled=?,email_recipients=? WHERE id=?""",
                         (device_id, name, kind, target, request.form.get("ssh_host", "").strip(),
                          request.form.get("ssh_user", "").strip(), ssh_port, interval, threshold,
                          snmp_user if kind == "snmp" else "", auth_enc if kind == "snmp" else "",
                          priv_enc if kind == "snmp" else "", snmp_unit if kind == "snmp" else "", snmp_auth_protocol if kind == "snmp" else "SHA1",
                          None, snmp_threshold_operator if kind in ("snmp", "mikrotik_rssi") else "",
                          (float(snmp_threshold_value) if kind in ("snmp", "mikrotik_rssi") and snmp_threshold_value else None),
                          1 if request.form.get("email_enabled") else 0, request.form.get("email_recipients", "").strip(), check_id))
            db().commit()
            flash("Prüfung wurde aktualisiert.", "success")
            return redirect(url_for("index") if request.form.get("save_action") == "save_back" else url_for("check_edit", check_id=check_id))
    profile = db().execute("SELECT username,auth_protocol FROM snmp_device_credentials WHERE device_id=?", (check["device_id"],)).fetchone()
    return render_template("check_form.html", devices=devices, check=check, editing=True, snmp_profile=profile)


@app.get("/api/devices/<int:device_id>/snmp-profile")
@logged_in
def api_snmp_profile(device_id):
    profile = db().execute("SELECT username,auth_protocol FROM snmp_device_credentials WHERE device_id=?", (device_id,)).fetchone()
    return jsonify(dict(profile) if profile else {})


@app.post("/checks/<int:check_id>/delete")
@logged_in
def check_delete(check_id):
    conn = db()
    delete_events = request.form.get("delete_events") == "1"
    if delete_events:
        conn.execute("DELETE FROM events WHERE check_id=?", (check_id,))
    cur = conn.execute("DELETE FROM checks WHERE id=?", (check_id,))
    conn.commit()
    if cur.rowcount:
        flash("Prüfung und zugehörige Ereignisse wurden gelöscht." if delete_events else "Prüfung wurde gelöscht. Ereignisse bleiben im Protokoll erhalten.", "success")
    else:
        flash("Prüfung nicht gefunden.", "error")
    return redirect(url_for("index"))


@app.post("/checks/<int:check_id>/run")
@logged_in
def check_run_now(check_id):
    if setting("maintenance_mode", "0") == "1":
        flash("Wartungsmodus ist aktiv. Manuelle Prüfungen sind vorübergehend pausiert.", "error")
        return redirect(url_for("index"))
    check = db().execute("""SELECT c.*,d.name AS device_name,d.address AS device_address,s.name AS site_name,m.username AS api_username,m.password_encrypted AS api_password_encrypted,m.port AS api_port,m.use_tls AS api_use_tls
      FROM checks c JOIN devices d ON d.id=c.device_id JOIN sites s ON s.id=d.site_id LEFT JOIN mikrotik_api_credentials m ON m.device_id=d.id
      WHERE c.id=?""", (check_id,)).fetchone()
    if check is None:
        flash("Prüfung nicht gefunden.", "error")
        return redirect(url_for("index"))
    lock = check_lock(check_id)
    if not lock.acquire(blocking=False):
        flash("Diese Prüfung läuft bereits. Bitte warte einen Moment.", "error")
        return redirect(url_for("index"))
    try:
        status, message = execute_and_record_check(db(), check)
        flash(f"Sofortprüfung abgeschlossen: {check_status_label(check['check_type'], status, message)} – {message}", "success" if status == "online" else "error")
    except Exception:
        app.logger.exception("Manuelle Prüfung %s fehlgeschlagen", check_id)
        flash("Die Sofortprüfung ist fehlgeschlagen. Details stehen im Dienstprotokoll.", "error")
    finally:
        lock.release()
    return redirect(url_for("index"))


@app.route("/checks/<int:check_id>/toggle", methods=["POST"])
@logged_in
def check_toggle(check_id):
    is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    if setting("maintenance_mode", "0") == "1":
        message = "Im Wartungsmodus können einzelne Prüfungen nicht umgeschaltet werden."
        if is_ajax:
            return jsonify(ok=False, message=message), 409
        flash(message, "error")
        return redirect(url_for("index"))
    db().execute("UPDATE checks SET enabled=1-enabled WHERE id=?", (check_id,))
    db().commit()
    row = db().execute("SELECT enabled FROM checks WHERE id=?", (check_id,)).fetchone()
    if is_ajax:
        return jsonify(ok=True, enabled=bool(row["enabled"]))
    return redirect(url_for("index"))


@app.post("/maintenance/toggle")
@logged_in
def maintenance_toggle():
    active = setting("maintenance_mode", "0") == "1"
    set_setting("maintenance_mode", "0" if active else "1")
    if active:
        flash("Wartungsmodus beendet. Alle Prüfungen laufen mit ihrem vorherigen Aktivierungsstatus weiter.", "success")
    else:
        flash("Wartungsmodus aktiviert. Alle automatischen und manuellen Prüfungen sind pausiert; die individuellen Aktivierungsstatus bleiben unverändert.", "success")
    return redirect(url_for("settings"))


@app.route("/settings", methods=["GET", "POST"])
@logged_in
def settings():
    if request.method == "POST":
        if request.form.get("reset_colors"):
            defaults = {
                "accent_color": "#3984d6",
                "ui_color": "#3984d6",
                "background_color": "#0b1220",
                "box_background_color": "#172438",
            }
            for key, value in defaults.items():
                set_setting(key, value)
            flash("Alle Farbeinstellungen wurden auf die Standardwerte zurückgesetzt.", "success")
            return redirect(url_for("settings"))
        for key in ("telegram_token", "telegram_chat_id", "telegram_allowed_users", "smtp_host", "smtp_port", "smtp_username", "smtp_security", "smtp_sender", "email_central_recipient"):
            set_setting(key, request.form.get(key, "").strip())
        smtp_password = request.form.get("smtp_password", "")
        if smtp_password:
            set_setting("smtp_password_encrypted", encrypt_snmp_secret(smtp_password))
        if request.form.get("test_email"):
            test_recipient = email_recipients_from_text(request.form.get("email_test_recipient", ""))
            if not test_recipient:
                flash("Bitte eine gültige Test-E-Mail-Adresse eingeben.", "error")
            else:
                ok, detail = send_email("Network Monitor – Testnachricht", "Die E-Mail-Konfiguration funktioniert.", test_recipient)
                flash(detail if ok else "E-Mail-Test fehlgeschlagen: " + detail, "success" if ok else "error")
            return redirect(url_for("settings"))
        accent_color = request.form.get("accent_color", "#3984d6").strip().lower()
        if not re.fullmatch(r"#[0-9a-f]{6}", accent_color):
            flash("Ungültige Akzentfarbe. Bitte einen gültigen HEX-Farbwert wählen.", "error")
            return redirect(url_for("settings"))
        set_setting("accent_color", accent_color)
        ui_color = request.form.get("ui_color", "#3984d6").strip().lower()
        if not re.fullmatch(r"#[0-9a-f]{6}", ui_color):
            flash("Ungültige UI-Farbe. Bitte einen gültigen HEX-Farbwert wählen.", "error")
            return redirect(url_for("settings"))
        set_setting("ui_color", ui_color)
        background_color = request.form.get("background_color", "#0b1220").strip().lower()
        if not re.fullmatch(r"#[0-9a-f]{6}", background_color):
            flash("Ungültige Hintergrundfarbe. Bitte einen gültigen HEX-Farbwert wählen.", "error")
            return redirect(url_for("settings"))
        set_setting("background_color", background_color)
        box_background_color = request.form.get("box_background_color", "#172438").strip().lower()
        if not re.fullmatch(r"#[0-9a-f]{6}", box_background_color):
            flash("Ungültige Boxenhintergrundfarbe. Bitte einen gültigen HEX-Farbwert wählen.", "error")
            return redirect(url_for("settings"))
        set_setting("box_background_color", box_background_color)
        flash("Einstellungen gespeichert.", "success")
        if request.form.get("test_message"):
            telegram_send("✅ Network Monitor: Testnachricht erfolgreich.")
            flash("Testnachricht wurde angefordert.", "success")
        return redirect(url_for("settings"))
    return render_template("settings.html", token=setting("telegram_token"), chat=setting("telegram_chat_id"),
                           allowed=setting("telegram_allowed_users"), smtp_host=setting("smtp_host"), smtp_port=setting("smtp_port", "587"), smtp_username=setting("smtp_username"), smtp_security=setting("smtp_security", "starttls"), smtp_sender=setting("smtp_sender"), email_central_recipient=setting("email_central_recipient"), smtp_password_configured=bool(setting("smtp_password_encrypted")), accent_color=setting("accent_color", "#3984d6"), ui_color=setting("ui_color", "#3984d6"), background_color=setting("background_color", "#0b1220"), box_background_color=setting("box_background_color", "#172438"), maintenance_mode=setting("maintenance_mode", "0") == "1")


def update_metadata(key, value):
    """Persistiert Update-Informationen unabhängig vom Flask-Request-Kontext."""
    conn = sqlite3.connect(DB_PATH, timeout=15)
    try:
        conn.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        conn.commit()
    finally:
        conn.close()


def read_update_metadata(key, default=""):
    conn = sqlite3.connect(DB_PATH, timeout=15)
    try:
        row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else default
    finally:
        conn.close()


def recover_last_update_metadata():
    """Versucht, einen vor Einführung der Update-Historie erfolgten Fast-Forward nachzutragen."""
    existing = read_update_metadata("update_last_success_at")
    if existing:
        return existing, read_update_metadata("update_last_success_commit")
    try:
        log = run_update_command(
            ["git", "reflog", "-n", "50", "--date=iso", "--format=%gD%x09%gs"],
            timeout=10,
        )
        for line in log.splitlines():
            selector, _, subject = line.partition("\t")
            if "merge FETCH_HEAD: Fast-forward" not in subject:
                continue
            stamp = selector.rsplit("{", 1)[-1].rstrip("}")
            parsed = datetime.fromisoformat(stamp)
            recovered_at = parsed.astimezone(timezone.utc).isoformat(timespec="seconds")
            commit = run_update_command(["git", "rev-parse", "HEAD"], timeout=10)
            update_metadata("update_last_success_at", recovered_at)
            update_metadata("update_last_success_commit", commit)
            return recovered_at, commit
    except Exception:
        app.logger.info("Keine frühere Update-Zeit aus dem Git-Reflog rekonstruierbar", exc_info=True)
    return "", ""


def github_main_commit():
    result = subprocess.run(
        ["git", "ls-remote", "https://github.com/dl1nux/network-monitor.git", "refs/heads/main"],
        cwd=APP_DIR, capture_output=True, text=True, timeout=20, check=False,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )
    if result.returncode:
        raise RuntimeError((result.stderr or "GitHub-Version konnte nicht abgefragt werden.").strip()[-1000:])
    line = result.stdout.strip().splitlines()
    if not line:
        raise RuntimeError("GitHub hat keinen Commit für den Branch main geliefert.")
    return line[0].split()[0]


def run_update_command(args, timeout=300):
    result = subprocess.run(
        args, cwd=APP_DIR, capture_output=True, text=True, timeout=timeout,
        check=False, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    )
    if result.returncode:
        detail = (result.stderr or result.stdout or "Unbekannter Fehler").strip()
        raise RuntimeError(detail[-3000:])
    return result.stdout.strip()


def update_worker():
    global update_status
    old_commit = ""
    updated = False
    try:
        update_status = {"state": "läuft", "message": "GitHub-Version wird geprüft …", "started_at": now()}
        # Die Update-Quelle wird fest auf das offizielle Projekt gesetzt.
        run_update_command(["git", "remote", "set-url", "origin", "https://github.com/dl1nux/network-monitor.git"], timeout=15)
        branch = run_update_command(["git", "branch", "--show-current"], timeout=15)
        if branch != "main":
            raise RuntimeError("Automatische Aktualisierungen sind nur für den Branch main aktiviert.")
        changes = run_update_command(["git", "status", "--porcelain"], timeout=15)
        if changes:
            raise RuntimeError("Im Installationsverzeichnis liegen lokale Änderungen. Bitte sichere oder entferne sie zuerst.")
        old_commit = run_update_command(["git", "rev-parse", "HEAD"], timeout=15)
        update_status["message"] = "Suche nach neuen Commits auf GitHub …"
        run_update_command(["git", "fetch", "--prune", "origin", "main"], timeout=120)
        new_commit = run_update_command(["git", "rev-parse", "FETCH_HEAD"], timeout=15)
        if new_commit == old_commit:
            update_status = {"state": "aktuell", "message": "Die installierte Version ist bereits auf dem neuesten Stand.", "started_at": update_status["started_at"]}
            return

        update_status["message"] = "Sichere die Datenbank und lade die neue Version …"
        database = Path(DB_PATH)
        if database.exists():
            backup_path = database.with_name(database.name + ".vor-update-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".bak")
            source = sqlite3.connect(str(database), timeout=30)
            target = sqlite3.connect(str(backup_path), timeout=30)
            try:
                source.backup(target)
            finally:
                target.close()
                source.close()

        run_update_command(["git", "merge", "--ff-only", "FETCH_HEAD"], timeout=120)
        updated = True
        update_status["message"] = "Python-Abhängigkeiten werden aktualisiert …"
        run_update_command([str(APP_DIR / "venv" / "bin" / "pip"), "install", "-r", str(APP_DIR / "requirements.txt")], timeout=300)
        run_update_command([str(APP_DIR / "venv" / "bin" / "python"), "-m", "py_compile", str(APP_DIR / "app.py")], timeout=60)
        update_metadata("update_last_success_at", now())
        update_metadata("update_last_success_commit", new_commit)
        update_status = {"state": "neustart", "message": "Aktualisierung erfolgreich. Die Anwendung wird mit der neuen Version neu gestartet …", "started_at": update_status["started_at"]}
        os.execv(sys.executable, [sys.executable, str(APP_DIR / "app.py")])
    except Exception as exc:
        if updated and old_commit:
            try:
                run_update_command(["git", "reset", "--hard", old_commit], timeout=60)
                run_update_command([str(APP_DIR / "venv" / "bin" / "pip"), "install", "-r", str(APP_DIR / "requirements.txt")], timeout=300)
            except Exception:
                app.logger.exception("Rollback der Aktualisierung fehlgeschlagen")
        app.logger.exception("Aktualisierung fehlgeschlagen")
        update_status = {"state": "fehler", "message": str(exc), "started_at": update_status.get("started_at", "")}
    finally:
        update_lock.release()


@app.route("/update", methods=["GET", "POST"])
@logged_in
def update():
    if request.method == "POST":
        if update_lock.acquire(blocking=False):
            update_status.update({"state": "wartet", "message": "Aktualisierung wird vorbereitet …", "started_at": now()})
            threading.Thread(target=update_worker, name="github-update", daemon=True).start()
            flash("Die Aktualisierung wurde gestartet. Die Seite zeigt den Fortschritt an.", "success")
        else:
            flash("Eine Aktualisierung läuft bereits.", "error")
        return redirect(url_for("update"))
    try:
        installed_full = run_update_command(["git", "rev-parse", "HEAD"], timeout=10)
        installed_commit = installed_full[:7]
    except Exception:
        installed_full = ""
        installed_commit = "unbekannt"
    try:
        available_full = github_main_commit()
        available_commit = available_full[:7]
        version_check_error = ""
    except Exception as exc:
        available_full = ""
        available_commit = "nicht erreichbar"
        version_check_error = str(exc)
    if installed_full and available_full:
        version_relation = "aktuell" if installed_full == available_full else "update"
    else:
        version_relation = "unbekannt"
    last_success_at, last_success_commit = recover_last_update_metadata()
    return render_template(
        "update.html", status=update_status, installed_commit=installed_commit,
        available_commit=available_commit, version_relation=version_relation,
        version_check_error=version_check_error, last_success_at=last_success_at,
        last_success_commit=last_success_commit,
    )


@app.get("/backup/export")
@logged_in
def backup_export():
    conn = db()
    sites = conn.execute("SELECT * FROM sites ORDER BY id").fetchall()
    devices = conn.execute("SELECT * FROM devices ORDER BY id").fetchall()
    checks = conn.execute("SELECT * FROM checks ORDER BY id").fetchall()
    site_index = {row["id"]: i for i, row in enumerate(sites)}
    device_index = {row["id"]: i for i, row in enumerate(devices)}
    payload = {
        "format": "network-monitor-definitions", "version": 1,
        "sites": [{"name": x["name"], "description": x["description"]} for x in sites],
        "devices": [{"site_index": site_index[x["site_id"]], "name": x["name"], "address": x["address"],
                     "device_type": x["device_type"], "notes": x["notes"]} for x in devices],
        "checks": [{"device_index": device_index[x["device_id"]], "name": x["name"], "check_type": x["check_type"],
                    "target": x["target"], "ssh_host": x["ssh_host"], "ssh_user": x["ssh_user"],
                    "ssh_port": x["ssh_port"], "interval_seconds": x["interval_seconds"],
                    "failure_threshold": x["failure_threshold"], "enabled": x["enabled"],
                     "snmp_username": x["snmp_username"], "snmp_unit": x["snmp_unit"], "snmp_auth_protocol": x["snmp_auth_protocol"],
                    "snmp_threshold_operator": x["snmp_threshold_operator"], "snmp_threshold_value": x["snmp_threshold_value"]} for x in checks]
    }
    response = jsonify(payload)
    response.headers["Content-Disposition"] = "attachment; filename=network-monitor-export.json"
    return response


@app.route("/backup", methods=["GET", "POST"])
@logged_in
def backup():
    if request.method == "GET":
        return render_template("backup.html")
    try:
        payload = json.loads(request.form.get("payload", "{}"))
        if not isinstance(payload, dict) or payload.get("format") != "network-monitor-definitions" or payload.get("version") != 1:
            raise ValueError("Unbekanntes Exportformat.")
        for key in ("sites", "devices", "checks"):
            if not isinstance(payload.get(key, []), list) or len(payload.get(key, [])) > 200:
                raise ValueError(f"Ungültige oder zu große Importliste: {key}.")
        selected_sites = {int(x) for x in request.form.getlist("site")}
        selected_devices = {int(x) for x in request.form.getlist("device")}
        selected_checks = {int(x) for x in request.form.getlist("check")}
        conn = db()
        site_map, device_map = {}, {}
        for i, site in enumerate(payload.get("sites", [])):
            if i in selected_sites:
                cur = conn.execute("INSERT INTO sites(name,description) VALUES(?,?)",
                                   (site["name"], site.get("description", "")))
                site_map[i] = cur.lastrowid
        for i, device in enumerate(payload.get("devices", [])):
            parent = int(device.get("site_index", -1))
            if i in selected_devices and parent in site_map:
                cur = conn.execute("INSERT INTO devices(site_id,name,address,device_type,notes) VALUES(?,?,?,?,?)",
                    (site_map[parent], device["name"], device["address"], device.get("device_type","other"), device.get("notes","")))
                device_map[i] = cur.lastrowid
        for i, check in enumerate(payload.get("checks", [])):
            parent = int(check.get("device_index", -1))
            if i in selected_checks and parent in device_map:
                check_type = check.get("check_type")
                if check_type not in ("ping", "systemd", "snmp", "mikrotik_rssi"):
                    raise ValueError("Ungültiger Prüftyp im Import.")
                is_snmp = check_type == "snmp"
                has_threshold = check_type in ("snmp", "mikrotik_rssi")
                conn.execute("""INSERT INTO checks(device_id,name,check_type,target,ssh_host,ssh_user,ssh_port,interval_seconds,failure_threshold,enabled,
                                snmp_username,snmp_unit,snmp_auth_protocol,snmp_threshold_operator,snmp_threshold_value)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (device_map[parent], check["name"], check_type, check["target"], check.get("ssh_host",""),
                   check.get("ssh_user",""), check.get("ssh_port",22), check.get("interval_seconds",300),
                   check.get("failure_threshold",3), 0 if is_snmp else check.get("enabled",1),
                   check.get("snmp_username","") if is_snmp else "",
                   check.get("snmp_unit","") if is_snmp else "",
                   check.get("snmp_auth_protocol","SHA1") if is_snmp else "SHA1",
                   check.get("snmp_threshold_operator","") if has_threshold else "",
                   check.get("snmp_threshold_value") if has_threshold else None))
        conn.commit()
        flash("Ausgewählte Definitionen wurden importiert.", "success")
    except Exception as exc:
        db().rollback()
        flash(f"Import fehlgeschlagen: {exc}", "error")
    return redirect(url_for("backup"))


@app.get("/api/status")
@logged_in
def api_status():
    return jsonify([dict(r) for r in dashboard_data()])


@app.post("/events/<int:event_id>/delete")
@logged_in
def event_delete(event_id):
    cur = db().execute("DELETE FROM events WHERE id=?", (event_id,))
    db().commit()
    flash("Ereignis wurde gelöscht." if cur.rowcount else "Ereignis nicht gefunden.", "success" if cur.rowcount else "error")
    return redirect(url_for("events"))


@app.get("/events")
@logged_in
def events():
    rows = db().execute("SELECT e.*,COALESCE(c.check_type,e.check_type,'ping') AS check_type FROM events e LEFT JOIN checks c ON c.id=e.check_id ORDER BY e.id DESC LIMIT 200").fetchall()
    return render_template("events.html", rows=rows)


@app.context_processor
def inject_globals():
    return {
        "current_user": session.get("username"),
        "accent_color": setting("accent_color", "#3984d6"),
        "ui_color": setting("ui_color", "#3984d6"),
        "background_color": setting("background_color", "#0b1220"),
        "box_background_color": setting("box_background_color", "#172438"),
    }


@app.after_request
def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if app.config["SESSION_COOKIE_SECURE"]:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


@app.before_request
def require_setup():
    if request.endpoint not in ("setup", "static") and db().execute("SELECT COUNT(*) n FROM users").fetchone()["n"] == 0:
        return redirect(url_for("setup"))


def start_background():
    if not scheduler.running:
        scheduler.add_job(monitor_tick, "interval", seconds=POLL_SECONDS, id="monitor", max_instances=1, coalesce=True)
        scheduler.add_job(telegram_poll, "interval", seconds=10, id="telegram", max_instances=1, coalesce=True)
        scheduler.add_job(telegram_outbox_tick, "interval", seconds=10, id="telegram_outbox", max_instances=1, coalesce=True)
        scheduler.start()


init_db()
start_background()

if __name__ == "__main__":
    app.run(host=os.environ.get("NM_HOST", "127.0.0.1"), port=int(os.environ.get("NM_PORT", "8080")), debug=False)
