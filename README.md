# Network Monitor

Ein schlankes, selbst gehostetes Monitoring für Netzwerke und Linux-Dienste. Geeignet für Raspberry Pi, Linux-PCs mit x86-Prozessor und virtuelle Maschinen.

> **Erste Version (MVP):** Weboberfläche auf Flask-Basis, Verwaltung von Standorten, Geräten und Prüfungen, ICMP-Ping und Überwachung entfernter systemd-Dienste per SSH, Telegram-Störungs- und Entwarnungsmeldungen, geschützte Administration sowie selektiver JSON-Import und -Export.

## Funktionen

- Zentrales Dashboard für alle Standorte, Geräte und Überwachungsprüfungen.
- Hierarchische Struktur: **Standort → Gerät → eine oder mehrere Prüfungen**.
- Unterstützte Prüfarten: ICMP-Ping und Status eines entfernten `systemd`-Dienstes per SSH.
- Einstellbares Prüfintervall und konfigurierbare Anzahl aufeinanderfolgender Fehlversuche.
- Telegram-Meldungen bei bestätigten Störungen und automatische Entwarnung, sobald die Prüfung wieder erfolgreich ist.
- Administrator-Anmeldung, Passwort-Hashing, CSRF-Schutz und sichere Sitzungs-Cookies.
- Export der Definitionen als JSON-Datei sowie Import mit individueller Auswahl von Standorten, Geräten und Prüfungen. Beim Import werden neue Einträge angelegt; bestehende Definitionen werden nicht überschrieben.
- SQLite-Datenbank; kein zusätzlicher Datenbankserver erforderlich.
- Betrieb als systemd-Dienst auf gängigen Linux-Distributionen und Raspberry Pi OS.

## Voraussetzungen

- Python 3.10 oder neuer.
- Linux-System mit `ping`, `ssh` (OpenSSH-Client) und `git`.
- Netzwerkzugriff vom Monitoring-Rechner auf die zu überwachenden Geräte.
- Für systemd-Prüfungen: SSH-Zugriff vom Monitoring-Rechner auf den Linux-Server sowie die Berechtigung, für den ausgewählten Dienst `systemctl show` auszuführen.
- Optional: ein Telegram-Bot und ein privater Telegram-Kanal.

## Schnellinstallation

### Installation in einem Schritt

Auf einem unterstützten Linux-System mit systemd genügt dieser Befehl:

```bash
curl -fsSLo /tmp/network-monitor-install.sh https://raw.githubusercontent.com/dl1nux/network-monitor/main/install.sh && sudo bash /tmp/network-monitor-install.sh && rm /tmp/network-monitor-install.sh
```

Das Skript installiert die benötigten Pakete, lädt das Projekt nach `/opt/network-monitor`, richtet einen eigenen Dienstbenutzer und eine Python-Umgebung ein und aktiviert den systemd-Dienst. Unterstützt werden Paketmanager auf Debian/Raspberry Pi OS, Fedora/RHEL sowie Arch Linux.

Nach der Installation:

1. Ermittle die IP-Adresse des Servers mit `hostname -I`.
2. Öffne auf einem anderen Gerät im selben Netzwerk `http://SERVER-IP:8080`.
3. Lege beim ersten Aufruf das Administratorkonto mit einem langen, nur hier verwendeten Passwort an.

Die Anwendung lauscht standardmäßig auf allen Netzwerkschnittstellen (`0.0.0.0:8080`). Stelle sicher, dass eine eventuell aktive Firewall den TCP-Port 8080 aus deinem gewünschten Netzwerk zulässt. **Achtung:** Dieser direkte Zugriff verwendet unverschlüsseltes HTTP. Für nicht vollständig vertrauenswürdige Netze (insbesondere HAMNET) nutze stattdessen HTTPS über einen Reverse Proxy (siehe unten).

Nützliche Befehle:

```bash
sudo systemctl status network-monitor
sudo journalctl -u network-monitor -f
sudo systemctl restart network-monitor
```

Das Installationsskript legt die Anwendung unter `/opt/network-monitor`, die SQLite-Datenbank und den geheimen Anwendungsschlüssel unter `/var/lib/network-monitor` sowie die Umgebungsdatei unter `/etc/network-monitor/network-monitor.env` ab.

## Telegram einrichten (privater Kanal)

1. Öffne in Telegram den offiziellen Account **@BotFather** und sende den Befehl `/newbot`.
2. Folge den Anweisungen und kopiere den Bot-Token. Behandle ihn wie ein Passwort und speichere ihn niemals im Git-Repository.
3. Erstelle in Telegram einen **privaten Kanal** (Neue Nachricht → Neuer Kanal → Privat).
4. Füge den Bot als Administrator zum Kanal hinzu. Er benötigt die Berechtigung, Nachrichten zu veröffentlichen.
5. Ermittle die Kanal-ID. Eine Möglichkeit: Leite vorübergehend einen Beitrag aus dem Kanal an einen Bot wie `@userinfobot` weiter. Alternativ kannst du nach dem Hinzufügen des Bots die Telegram-Bot-API-Methode `getUpdates` verwenden und dort die `channel_post.chat.id` auslesen. IDs privater Kanäle sind üblicherweise negative Zahlen, die mit `-100` beginnen.
6. Öffne in der Weboberfläche des Network Monitors **Einstellungen → Telegram**, trage Bot-Token und Kanal-ID ein und speichere die Angaben. Verwende anschließend **Testnachricht senden**.
7. Für interaktive Schaltflächen in Telegram trägst du deine persönliche numerische Telegram-Benutzer-ID in das Feld für erlaubte Benutzer-IDs ein. Mehrere IDs können durch Kommas getrennt werden. Dadurch sind Bot-Aktionen auf ausdrücklich freigegebene Konten beschränkt.

**Wichtig:** Ein privater Kanal eignet sich besonders für einseitige Alarmmeldungen. Die Inline-Schaltflächen des Bots können dazu dienen, eine Meldung zu bestätigen oder eine sofortige erneute Prüfung anzufordern. Die Anwendung führt keine Reparaturbefehle auf entfernten Systemen aus. Falls Telegram-Rückmeldungen vorübergehend nicht verfügbar sind, laufen die regulären zeitgesteuerten Prüfungen weiter.

Telegram-Bot-Tokens werden in der lokalen Anwendungsdatenbank gespeichert. Beschränke daher den Zugriff auf den Rechner und dessen Sicherungen. Sollte ein Token offengelegt werden, solltest du ihn über BotFather erneuern.

## Standorte, Geräte und Prüfungen anlegen

1. Melde dich an und lege einen Standort an, zum Beispiel Büro, Werkstatt oder Lager.
2. Öffne den Standort und füge Geräte mit Name, Adresse/IP, Gerätetyp und optionalen Notizen hinzu.
3. Lege für jedes Gerät eine oder mehrere Prüfungen an:
   - **Ping:** Zieladresse, Prüfintervall in Sekunden und Anzahl aufeinanderfolgender Fehlversuche.
   - **systemd:** SSH-Host, SSH-Benutzer, optionaler Port, Name der systemd-Unit und Prüfintervall. Richte vorher die SSH-Schlüsselanmeldung vom Monitoring-Rechner zum Zielsystem ein.
4. Verwende für SSH einen eigenen Benutzer mit möglichst wenigen Rechten und einen dedizierten SSH-Schlüssel. Hinterlege den Host-Schlüssel des Zielsystems in der Datei `known_hosts` des Dienstbenutzers. Deaktiviere keinesfalls die Host-Schlüsselprüfung. Die entfernte Prüfung liest ausschließlich den systemd-Status aus; sie startet keine Dienste neu.

Beispiel für die SSH-Einrichtung (auf dem Monitoring-Rechner als Dienstbenutzer ausführen):

```bash
ssh-keygen -t ed25519 -f ~/.ssh/network_monitor_ed25519
ssh-copy-id -i ~/.ssh/network_monitor_ed25519.pub monitor@192.0.2.10
ssh monitor@192.0.2.10 'systemctl show nginx.service --property=ActiveState --value'
```

Die MVP-Version verwendet den SSH-Schlüssel, der dem Dienstbenutzer zur Verfügung steht. Falls ein bestimmter Schlüssel benötigt wird, kannst du ihn in der SSH-Client-Konfiguration für den jeweiligen Host festlegen (zum Beispiel in `~/.ssh/config`). Achte dabei auf restriktive Dateiberechtigungen.

## Import und Export

Öffne **Einstellungen → Sicherung / Import**, um einen JSON-Export herunterzuladen. Beim Import kannst du auswählen, welche Standorte, Geräte und Prüfungen übernommen werden sollen.

Der Import ist ergänzend: Es werden neue Datensätze mit neuen IDs angelegt. Bestehende Definitionen bleiben unverändert. Zugangsdaten, Passwörter, Telegram-Tokens, Ereignisverläufe und Benutzerkonten sind bewusst nicht Bestandteil des Exports.

Bewahre Sicherungskopien an einem sicheren Ort auf. Der Export enthält Namen, Adressen und Monitoring-Konfigurationen deiner Infrastruktur und kann daher vertrauliche Informationen enthalten.

## Sicherheitshinweise

- Bei der Ersteinrichtung wird der erste Administrator angelegt. Dashboard und sämtliche Verwaltungsfunktionen sind ausschließlich nach Login erreichbar.
- Bei Neuinstallation bindet die Anwendung an `0.0.0.0:8080` und ist damit netzwerkweit erreichbar. HTTP auf Port 8080 ist unverschlüsselt; in nicht vertrauenswürdigen Netzen sollte der Zugriff über einen HTTPS-Reverse-Proxy erfolgen. In diesem Proxy-Betrieb die Anwendung auf `127.0.0.1` begrenzen und Port 8080 nicht im Netzwerk freigeben.
- Fehlgeschlagene Anmeldungen werden je Client-IP begrenzt (maximal fünf Versuche innerhalb von 15 Minuten); Ereignisse werden protokolliert. Das Limit liegt im Prozessspeicher und wird bei einem Neustart zurückgesetzt.
- Passwörter werden mit Werkzeug gehasht. CSRF-Schutz ist aktiviert. Sitzungs-Cookies sind HTTP-only und SameSite=Lax; `Secure` wird mit `NM_COOKIE_SECURE=1` eingeschaltet.
- Zusätzliche HTTP-Sicherheitsheader und ein Größenlimit von 1 MiB für Requests sind aktiviert. JSON-Importlisten sind auf jeweils 200 Einträge begrenzt.
- SSH-Prüfungen verwenden OpenSSH im Batch-Modus und behalten die Host-Schlüsselprüfung bei. Verwende schlüsselbasierte Anmeldung und Benutzer mit möglichst wenigen Rechten.
- Die Anwendung startet keine Dienste automatisch neu und nimmt keine Änderungen an überwachten Servern vor.
- Sichere die Verzeichnisse `/var/lib/network-monitor` und `/etc/network-monitor/network-monitor.env` geschützt.

## Konfiguration

Das Installationsskript erstellt die Datei:

```text
/etc/network-monitor/network-monitor.env
```

Wichtige Einstellungen:

- `NM_HOST`: Netzwerkadresse, an die der Webserver gebunden wird (Installationsstandard: `0.0.0.0` für Zugriff aus dem gesamten Netzwerk; für Reverse-Proxy-Betrieb auf `127.0.0.1` setzen).
- `NM_PORT`: HTTP-Port (Standard: `8080`, intern hinter dem Reverse Proxy).
- `NM_COOKIE_SECURE`: auf `1` setzen, sobald HTTPS am Reverse Proxy aktiv ist; dann werden sichere Cookies und HSTS aktiviert (Standard: `0`).
- `NM_SECRET_KEY`: geheimer Schlüssel für Flask-Sitzungen (wird vom Installationsskript erzeugt).
- `NM_DATABASE`: Pfad zur SQLite-Datenbank (Standard: `/var/lib/network-monitor/network-monitor.sqlite3`).
- `NM_POLL_SECONDS`: Takt des Hintergrund-Planers in Sekunden (Standard: `5`).

Nach Änderungen an den Umgebungsvariablen muss der Dienst neu gestartet werden:

```bash
sudo systemctl restart network-monitor
```

## HTTPS einrichten (optional, empfohlen)

Für den HTTPS-Betrieb bindet die Anwendung nur lokal an `127.0.0.1:8080`; ein Reverse Proxy übernimmt HTTPS und leitet Anfragen lokal weiter. **Caddy** ist dafür besonders einfach: Es kann Zertifikate automatisch beziehen und erneuern.

### 1. Caddy installieren (Debian / Raspberry Pi OS)

```bash
sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https curl
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update
sudo apt install -y caddy
```

Öffne zunächst die Caddy-Konfiguration:

```bash
sudo nano /etc/caddy/Caddyfile
```

Ersetze den vorhandenen Inhalt mit einer der folgenden Varianten und speichere die Datei.

### 2. Zertifikatsvariante wählen

**Variante A – öffentlich validierter Zertifikatsname (Let's Encrypt)**

Voraussetzungen: Du besitzt einen Domainnamen, dessen DNS auf den Server zeigt, und der Server ist für die ACME-Prüfung von außen erreichbar. Für die übliche HTTP-/TLS-Prüfung müssen TCP-Port 80 und 443 von den Validierungsservern erreichbar sein. Das ist bei einem ausschließlich im HAMNET erreichbaren Server normalerweise nicht gegeben. Wenn diese Voraussetzungen erfüllt sind, genügt folgende Caddy-Konfiguration; Caddy beschafft und erneuert das Zertifikat automatisch:

```caddyfile
monitor.example.org {
    reverse_proxy 127.0.0.1:8080
}
```

Ersetze `monitor.example.org` durch deinen echten Hostnamen. DNS und Firewall müssen passend eingerichtet sein.

**Variante B – nur HAMNET / internes Zertifikat**

Wenn der Server nicht aus dem öffentlichen Internet erreichbar ist, kann Caddy eine eigene lokale Zertifizierungsstelle verwenden. Das Zertifikat wird automatisch verwaltet und erneuert, ist auf Clients aber erst vertrauenswürdig, nachdem du das Caddy-Root-Zertifikat dort als vertrauenswürdige CA installiert hast.

Beispiel mit einem HAMNET-DNS-Namen:

```caddyfile
https://monitor.<dein-hamnet-dns-name> {
    tls internal
    reverse_proxy 127.0.0.1:8080
}
```

Alternativ kann als Adresse eine feste IP verwendet werden, z. B. `https://192.0.2.20`; trage dann genau diese IP im Caddyfile ein. Verwende eine tatsächlich für deinen Standort konfigurierte Adresse.

Nach dem Speichern der Konfiguration muss die Anwendung für den Proxy-Betrieb lokal gebunden sein. Setze dazu in `/etc/network-monitor/network-monitor.env`:

```ini
NM_HOST=127.0.0.1
NM_PORT=8080
NM_COOKIE_SECURE=1
```

Starte anschließend beide Dienste neu bzw. lade Caddy neu:

```bash
sudo systemctl restart network-monitor
sudo systemctl reload caddy
sudo systemctl status caddy
```

Gib in der Firewall nur den benötigten Zugriff auf TCP-Port 443 frei (bei Let's Encrypt zusätzlich je nach Validierung Port 80). Port 8080 muss nicht aus dem Netzwerk erreichbar sein.

Das lokale Root-Zertifikat liegt bei der Paketinstallation üblicherweise hier:

```text
/var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt
```

Übertrage nur das öffentliche `root.crt` sicher auf die zugreifenden Clients und installiere es dort als vertrauenswürdige Stammzertifizierungsstelle. **Niemals** den privaten Schlüssel aus dem Caddy-Datenverzeichnis verteilen. Caddy muss Schreibzugriff auf sein Datenverzeichnis behalten; sichere dieses Verzeichnis entsprechend.

### 3. Sichere Cookies aktivieren

Rufe die Anwendung danach ausschließlich über `https://...` auf. Bei aktivem Secure-Cookie funktioniert eine Anmeldung über unverschlüsseltes HTTP absichtlich nicht. HTTP-Port 8080 bleibt bei `NM_HOST=127.0.0.1` nur lokal erreichbar.

### 4. Erneuerung prüfen

Caddy erneuert verwaltete Zertifikate automatisch. Der Caddy-Dienst muss dafür laufen und sein Datenverzeichnis behalten. Bei Let's Encrypt müssen die Validierungsbedingungen auch zum Erneuerungszeitpunkt erfüllt sein. Bei `tls internal` erfolgt die Erneuerung lokal; die Clients müssen weiterhin der Caddy-Root-CA vertrauen.

## Aktualisierung

Die Anwendung kann direkt über die Weboberfläche aktualisiert werden:

1. Melde dich als Administrator an.
2. Öffne **Aktualisierung** in der oberen Navigation.
3. Klicke auf **Jetzt auf GitHub aktualisieren**.
4. Warte, bis die neue Version installiert und die Anwendung automatisch neu gestartet wurde.

Die Update-Funktion prüft ausschließlich das offizielle Repository `dl1nux/network-monitor` und den Branch `main`. Sie bricht ab, wenn lokale Änderungen im Installationsverzeichnis vorhanden sind. Vor dem Einspielen wird – sofern die Datenbankdatei existiert – eine SQLite-Sicherung im Datenbankverzeichnis angelegt. Anschließend werden die GitHub-Änderungen per Fast-Forward übernommen, Python-Abhängigkeiten aktualisiert und die Anwendung auf Syntaxfehler geprüft. Bei einem Fehler nach dem Einspielen wird versucht, den vorherigen Git-Stand wiederherzustellen.

Während des Neustarts ist die Weboberfläche kurzzeitig nicht erreichbar. Die Datenbank und die Konfiguration unter `/var/lib/network-monitor` beziehungsweise `/etc/network-monitor` bleiben erhalten.

Alternativ ist weiterhin eine manuelle Aktualisierung per SSH möglich:

```bash
cd /opt/network-monitor
sudo -u network-monitor git pull --ff-only origin main
sudo -u network-monitor /opt/network-monitor/venv/bin/pip install -r requirements.txt
sudo systemctl restart network-monitor
```

**Hinweis:** Die Update-Funktion führt Programmcode aus dem öffentlichen GitHub-Repository mit den Rechten des Dienstbenutzers aus. Aktualisiere daher nur aus dem offiziellen Projekt-Repository und sichere deine Daten regelmäßig.

## Entwicklung

Für eine lokale Entwicklungsumgebung:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# NM_SECRET_KEY und NM_DATABASE in .env setzen oder als Umgebungsvariablen exportieren
python app.py
```

Für den produktiven Betrieb sollte der mitgelieferte systemd-Dienst und nicht der Flask-Entwicklungsserver verwendet werden.

## Lizenz

Dieses Projekt steht unter der **MIT-Lizenz**. Weitere Informationen findest du in der Datei [LICENSE](LICENSE).

## Aktueller Entwicklungsstand

Dies ist eine erste Implementierung. Folgende Funktionen sind Erweiterungen für zukünftige Versionen und noch nicht Bestandteil des aktuellen MVP:

- SNMP-Abfragen
- Überwachung von Windows-Diensten
- Überwachung von Docker-Containern
- Messwert- und Ereignisverläufe mit Diagrammen
- Mehrere Benutzerrollen
- Erweiterte Regeln für die Benachrichtigung

Beiträge, Verbesserungsvorschläge und Fehlermeldungen sind willkommen.
