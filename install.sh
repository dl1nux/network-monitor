#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/opt/network-monitor"
DATA_DIR="/var/lib/network-monitor"
ETC_DIR="/etc/network-monitor"
SERVICE_USER="network-monitor"
REPO_URL="https://github.com/dl1nux/network-monitor.git"

if [[ $EUID -ne 0 ]]; then
  echo "Bitte mit sudo ausführen: sudo bash install.sh" >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
if command -v apt-get >/dev/null 2>&1; then
  apt-get update
  apt-get install -y git python3 python3-venv python3-pip iputils-ping openssh-client
elif command -v dnf >/dev/null 2>&1; then
  dnf install -y git python3 python3-pip iputils openssh-clients
elif command -v yum >/dev/null 2>&1; then
  yum install -y git python3 python3-pip iputils openssh-clients
elif command -v pacman >/dev/null 2>&1; then
  pacman -Sy --noconfirm git python python-pip iputils openssh
else
  echo "Nicht unterstützter Paketmanager. Bitte git, Python 3, venv, ping und ssh installieren." >&2
  exit 1
fi

if ! id "$SERVICE_USER" >/dev/null 2>&1; then
  useradd --system --home-dir "$DATA_DIR" --create-home --shell /usr/sbin/nologin "$SERVICE_USER"
fi
install -d -o "$SERVICE_USER" -g "$SERVICE_USER" "$APP_DIR" "$DATA_DIR"
install -d -m 0750 "$ETC_DIR"

# Das Repository gehört dem Dienstkonto. Git-Befehle deshalb ebenfalls
# als Dienstkonto ausführen, sonst blockiert Git "dubious ownership".
if [[ -d "$APP_DIR/.git" ]]; then
  chown -R "$SERVICE_USER:$SERVICE_USER" "$APP_DIR"
  runuser -u "$SERVICE_USER" -- git -C "$APP_DIR" pull --ff-only
elif [[ -f "$(pwd)/app.py" && -f "$(pwd)/requirements.txt" ]]; then
  runuser -u "$SERVICE_USER" -- git clone "$(pwd)" "$APP_DIR"
else
  runuser -u "$SERVICE_USER" -- git clone "$REPO_URL" "$APP_DIR"
fi
# Auch bei einer lokalen Erstinstallation bleibt GitHub die Update-Quelle.
runuser -u "$SERVICE_USER" -- git -C "$APP_DIR" remote set-url origin "$REPO_URL"
chown -R "$SERVICE_USER:$SERVICE_USER" "$APP_DIR" "$DATA_DIR"

runuser -u "$SERVICE_USER" -- python3 -m venv "$APP_DIR/venv"
runuser -u "$SERVICE_USER" -- "$APP_DIR/venv/bin/pip" install --upgrade pip
runuser -u "$SERVICE_USER" -- "$APP_DIR/venv/bin/pip" install -r "$APP_DIR/requirements.txt"

if [[ ! -f "$ETC_DIR/network-monitor.env" ]]; then
  SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
  cat > "$ETC_DIR/network-monitor.env" <<EOF
NM_HOST=0.0.0.0
NM_PORT=8080
NM_COOKIE_SECURE=0
NM_SECRET_KEY=$SECRET
NM_DATABASE=$DATA_DIR/network-monitor.sqlite3
NM_POLL_SECONDS=5
EOF
  chmod 0640 "$ETC_DIR/network-monitor.env"
  chown root:"$SERVICE_USER" "$ETC_DIR/network-monitor.env"
fi

cat > /etc/systemd/system/network-monitor.service <<EOF
[Unit]
Description=Network Monitor
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$SERVICE_USER
Group=$SERVICE_USER
WorkingDirectory=$APP_DIR
EnvironmentFile=$ETC_DIR/network-monitor.env
ExecStart=$APP_DIR/venv/bin/python $APP_DIR/app.py
Restart=always
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=read-only
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictSUIDSGID=true
LockPersonality=true
RestrictRealtime=true
ReadWritePaths=$DATA_DIR
UMask=0077

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now network-monitor
echo
echo "Installation abgeschlossen."
echo "Weboberfläche: http://<IP-DES-SERVERS>:8080 (im gesamten erreichbaren Netzwerk)"
echo "Hinweis: HTTP ist unverschlüsselt. Für HAMNET/Netze mit nicht vertrauenswürdigen Teilnehmern HTTPS per Reverse Proxy aktivieren."
echo "Erststart: Im Browser das erste Administratorkonto anlegen."
echo "Status: sudo systemctl status network-monitor"
echo "Logs:   sudo journalctl -u network-monitor -f"
echo "Konfiguration: $ETC_DIR/network-monitor.env"
