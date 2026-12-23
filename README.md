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

Mit Telegram kann Network Monitor Störungen und Entwarnungen in einen privaten Kanal senden. Für die Einrichtung benötigst du einen eigenen Bot und einen privaten Kanal.

### 1. Bot bei BotFather erstellen

1. Öffne in Telegram den offiziellen Bot **[@BotFather](https://t.me/BotFather)**.
2. Sende `/newbot`.
3. Gib einen Anzeigenamen für den Bot ein, zum Beispiel `Network Monitor`.
4. Lege anschließend einen eindeutigen Benutzernamen fest. Er muss auf `bot` enden, zum Beispiel `mein_netmonitor_bot`.
5. BotFather zeigt dir einen **HTTP-API-Token**. Kopiere ihn und bewahre ihn sicher auf. Der Token sieht ungefähr wie eine lange Zeichenfolge aus.

Der Token ist ein Geheimnis wie ein Passwort: Nicht in Chats, Screenshots, Tickets oder öffentliche Dateien kopieren. Wer den Token besitzt, kann deinen Bot steuern. Falls er versehentlich bekannt wird, kannst du ihn über BotFather widerrufen und einen neuen erzeugen.

### 2. Privaten Telegram-Kanal erstellen und Bot hinzufügen

1. Erstelle in Telegram einen neuen Kanal und wähle **Privat** als Kanaltyp.
2. Öffne die Kanalinformationen und gehe zu **Administratoren**.
3. Wähle **Administrator hinzufügen** und suche nach dem Benutzernamen deines Bots (zum Beispiel `@mein_netmonitor_bot`).
4. Füge den Bot als Administrator hinzu. Er benötigt mindestens die Berechtigung **Nachrichten posten**.
5. Veröffentliche nach dem Hinzufügen einen neuen Testbeitrag im Kanal.

Der Bot muss Administrator sein, damit er zuverlässig in den Kanal schreiben kann. Ein bloßes Mitglied reicht dafür nicht.

### 3. Kanal-ID ermitteln

Network Monitor benötigt neben dem Bot-Token die numerische ID des Zielkanals. Der Kanalname oder Einladungslink ist dafür nicht ausreichend. Private Kanal-IDs sind normalerweise negative Zahlen und beginnen häufig mit `-100`, zum Beispiel `-1001234567890`.

**Methode A – mit einem ID-Hilfsbot (wenn verfügbar):**

1. Leite einen Beitrag aus deinem Kanal an einen Telegram-ID-Hilfsbot wie [@userinfobot](https://t.me/userinfobot) weiter.
2. Prüfe, ob die Antwort ausdrücklich die ID des ursprünglichen Kanals nennt. Übernimm nicht versehentlich deine persönliche Benutzer-ID.
3. Wenn der Hilfsbot keine Kanal-ID ausgibt, verwende Methode B.

**Methode B – über die Telegram-Bot-API:**

Diese Methode verwendet deinen eigenen Bot. Network Monitor fragt die Bot-API im laufenden Betrieb selbst nach Callback-Aktionen ab. Deshalb muss der Dienst für die manuelle Abfrage kurz angehalten werden, damit sich nicht zwei Abfragen gegenseitig stören.

1. Stelle sicher, dass der Bot bereits Kanaladministrator ist und du einen **neuen** Beitrag im Kanal veröffentlicht hast.
2. Melde dich per SSH am Network-Monitor-Rechner an und halte den Dienst kurz an:

   ```bash
   sudo systemctl stop network-monitor
   ```

3. Rufe die Bot-API auf. Ersetze `DEIN_BOT_TOKEN` durch den Token aus Schritt 1:

   ```text
   https://api.telegram.org/botDEIN_BOT_TOKEN/getUpdates?allowed_updates=%5B%22channel_post%22%5D
   ```

   Behandle auch diese URL vertraulich: Sie enthält deinen Bot-Token. Gib sie nicht weiter und veröffentliche keinen Screenshot davon. Alternativ kannst du den Aufruf lokal im Terminal durchführen, ohne den Token in der Shell-History zu speichern:

   ```bash
   read -rsp "Bot-Token: " BOT_TOKEN; echo
   curl -sS --get "https://api.telegram.org/bot${BOT_TOKEN}/getUpdates" \
     --data-urlencode 'allowed_updates=["channel_post"]'
   unset BOT_TOKEN
   ```

4. In der JSON-Antwort sollte ein Eintrag mit `"channel_post"` erscheinen. Suche darin nach `"chat"` und dann nach `"id"`. Beispiel:

   ```json
   {
     "ok": true,
     "result": [
       {
         "channel_post": {
           "chat": {
             "id": -1001234567890,
             "title": "Mein Monitoring-Kanal",
             "type": "channel"
           }
         }
       }
     ]
   }
   ```

5. Übernimm ausschließlich die Zahl aus `channel_post.chat.id` – im Beispiel also `-1001234567890`. Wenn `"result": []` erscheint, hat Telegram für diese Abfrage keine passenden neuen Updates bereitgestellt. Prüfe, ob der Bot Administrator ist, veröffentliche einen weiteren neuen Kanalbeitrag und rufe die Adresse erneut auf.
6. Starte Network Monitor danach unbedingt wieder:

   ```bash
   sudo systemctl start network-monitor
   ```

   Prüfe bei Bedarf den Status mit `sudo systemctl status network-monitor`.

### 4. Bot in Network Monitor eintragen und testen

1. Öffne die Weboberfläche von Network Monitor und melde dich als Administrator an.
2. Öffne **Einstellungen → Telegram**.
3. Trage den vollständigen Bot-Token in das Token-Feld ein.
4. Trage die Kanal-ID einschließlich des Minuszeichens in das Feld für die Chat-/Kanal-ID ein.
5. Speichere die Einstellungen.
6. Klicke auf **Testnachricht senden**. Die Nachricht sollte im privaten Kanal erscheinen.

Wenn keine Nachricht ankommt, kontrolliere Token und Kanal-ID auf Tippfehler und stelle sicher, dass der Bot im richtigen Kanal Administrator ist und Nachrichten posten darf.

### 5. Telegram-Benutzer-ID für Schaltflächen freigeben (optional)

Wenn du die Inline-Schaltflächen in Alarmmeldungen verwenden möchtest, muss Network Monitor wissen, welche Telegram-Benutzer diese Aktionen ausführen dürfen.

1. Ermittle deine persönliche numerische Benutzer-ID mit einem ID-Hilfsbot, zum Beispiel [@userinfobot](https://t.me/userinfobot). Das ist deine **Benutzer-ID**, nicht die Kanal-ID.
2. Trage die numerische ID in Network Monitor im Feld für erlaubte Benutzer-IDs ein.
3. Mehrere Benutzer-IDs können durch Kommas getrennt werden.

Nur die hier eingetragenen Benutzer dürfen Bot-Aktionen über die Inline-Schaltflächen auslösen. Die Kanal-ID bleibt davon unabhängig.

**Hinweise zu Betrieb und Sicherheit:**

- Ein privater Kanal eignet sich für einseitige Alarm- und Entwarnungsmeldungen. Die Inline-Schaltflächen können eine Meldung bestätigen oder eine sofortige erneute Prüfung anfordern.
- Die Anwendung führt keine Reparaturbefehle auf entfernten Systemen aus. Wenn Telegram vorübergehend nicht erreichbar ist, laufen die regulären zeitgesteuerten Prüfungen weiter.
- Network Monitor speichert den Bot-Token in der lokalen Anwendungsdatenbank. Beschränke den Zugriff auf den Rechner und dessen Sicherungen.
- Gib den Bot-Token niemals an Dritte weiter. Falls er offengelegt wird, widerrufe ihn über BotFather und hinterlege den neuen Token in Network Monitor.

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

## SSH-Schlüssel manuell einrichten (Debian / Raspberry Pi OS)

Für Prüfungen vom Typ **systemd** verbindet sich Network Monitor per OpenSSH vom Monitoring-Rechner mit dem Zielgerät. Die Anwendung verwendet dabei den SSH-Benutzer und Port aus der Prüfungsdefinition, den Standard-SSH-Schlüssel des Dienstkontos sowie dessen `known_hosts`. Die Verbindung läuft im Batch-Modus; eine Passwortabfrage während der Prüfung ist nicht möglich. Die Host-Schlüsselprüfung bleibt ausdrücklich aktiviert.

Die folgenden Schritte richten die Schlüsselanmeldung manuell ein. Sie gelten für Debian-basierte Zielsysteme wie Debian und Raspberry Pi OS.

### 1. SSH-Server auf dem Zielgerät installieren

Auf dem Zielgerät (hier beispielhaft `10.0.0.100`) lokal oder über einen bereits vorhandenen Administrationszugang ausführen:

```bash
sudo apt update
sudo apt install -y openssh-server
sudo systemctl enable --now ssh
sudo systemctl status ssh
```

Der Dienst sollte als `active (running)` angezeigt werden. Stelle außerdem sicher, dass der SSH-Port (standardmäßig TCP 22) vom Network-Monitor-Rechner aus erreichbar ist.

### 2. Dedizierten Benutzer für die Überwachung anlegen

Auf dem Zielgerät einen eigenen, nicht privilegierten Benutzer anlegen:

```bash
sudo adduser --disabled-password --gecos "" monitor
```

Für die derzeitige Network-Monitor-Version genügt bei üblichen systemd-Systemdiensten normalerweise ein normaler Benutzer: Der Befehl `systemctl show UNIT --property=ActiveState --value` liest den Aktivierungsstatus aus, ohne den Dienst zu verändern oder Root-Rechte zu benötigen. Verwende daher **keine pauschale sudoers-Regel** und erteile dem Benutzer keine Administratorrechte. Falls eine spezielle Unit oder eine abweichende Systemkonfiguration die Abfrage verweigert, prüfe die konkrete Berechtigung separat, statt pauschal `NOPASSWD: ALL` einzurichten.

### 3. SSH-Schlüssel auf dem Monitoring-Rechner erzeugen

Die Schlüssel müssen dem Linux-Dienstkonto `network-monitor` gehören, unter dem die Anwendung läuft. Auf dem Monitoring-Rechner ausführen:

```bash
sudo -u network-monitor -H ssh-keygen -t ed25519 -f /var/lib/network-monitor/.ssh/id_ed25519 -N ""
```

Falls das Verzeichnis noch nicht existiert:

```bash
sudo install -d -o network-monitor -g network-monitor -m 700 /var/lib/network-monitor/.ssh
sudo -u network-monitor -H ssh-keygen -t ed25519 -f /var/lib/network-monitor/.ssh/id_ed25519 -N ""
```

Der private Schlüssel bleibt ausschließlich auf dem Monitoring-Rechner. Gib die Datei `/var/lib/network-monitor/.ssh/id_ed25519` niemals weiter. Nur die Datei mit der Endung `.pub` darf auf das Zielgerät kopiert werden.

### 4. Hostschlüssel des Zielgeräts verifizieren

Bevor der Monitoring-Rechner dem Zielgerät vertraut, vergleiche dessen SSH-Host-Fingerabdruck über einen unabhängigen, vertrauenswürdigen Weg.

Auf dem Zielgerät:

```bash
sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

Auf dem Monitoring-Rechner den vom Netzwerk angebotenen Fingerabdruck anzeigen:

```bash
ssh-keyscan -t ed25519 10.0.0.100 2>/dev/null | ssh-keygen -lf -
```

**Nur wenn beide Fingerabdrücke exakt übereinstimmen**, den Hostschlüssel für das Dienstkonto speichern. Bei abweichenden Fingerabdrücken nicht fortfahren, sondern Ursache klären.

```bash
sudo -u network-monitor -H sh -c 'umask 077; ssh-keyscan -H -t ed25519 10.0.0.100 >> /var/lib/network-monitor/.ssh/known_hosts'
sudo chown network-monitor:network-monitor /var/lib/network-monitor/.ssh/known_hosts
sudo chmod 600 /var/lib/network-monitor/.ssh/known_hosts
```

`ssh-keyscan` allein verifiziert keinen Server. Der Sicherheitsgewinn entsteht erst durch den vorherigen unabhängigen Fingerabdruckvergleich.

### 5. Öffentlichen Schlüssel zum Zielgerät übertragen

Auf dem Monitoring-Rechner:

```bash
sudo -u network-monitor -H ssh-copy-id -i /var/lib/network-monitor/.ssh/id_ed25519.pub monitor@10.0.0.100
```

`ssh-copy-id` fragt gegebenenfalls einmalig nach dem Passwort des Zielbenutzers. Da der Benutzer in Schritt 2 ohne Passwort angelegt wurde, muss dafür vorübergehend ein Passwort gesetzt oder der öffentliche Schlüssel auf einem anderen administrativen Weg in `/home/monitor/.ssh/authorized_keys` eingetragen werden.

Wenn du den Schlüssel manuell auf dem Zielgerät eintragen möchtest, zeige auf dem Monitoring-Rechner den öffentlichen Schlüssel an:

```bash
sudo cat /var/lib/network-monitor/.ssh/id_ed25519.pub
```

Auf dem Zielgerät als Administrator den Schlüssel in `/home/monitor/.ssh/authorized_keys` eintragen und die Rechte setzen:

```bash
sudo install -d -o monitor -g monitor -m 700 /home/monitor/.ssh
sudo nano /home/monitor/.ssh/authorized_keys
sudo chown monitor:monitor /home/monitor/.ssh/authorized_keys
sudo chmod 600 /home/monitor/.ssh/authorized_keys
```

Füge dort den vollständigen öffentlichen Schlüssel als einzelne Zeile ein.

### 6. Verbindung testen und Prüfung anlegen

Teste die Anmeldung vom Monitoring-Rechner als Dienstkonto:

```bash
sudo -u network-monitor -H ssh -o BatchMode=yes -o StrictHostKeyChecking=yes monitor@10.0.0.100 'systemctl show ssh.service --property=ActiveState --value'
```

Bei Erfolg sollte beispielsweise `active` ausgegeben werden. Schlägt der Test fehl, kontrolliere Benutzername, Netzwerk/Firewall, Dateirechte, `known_hosts` und die SSH-Protokolle auf dem Zielgerät (`sudo journalctl -u ssh`).

Lege anschließend in Network Monitor eine Prüfung vom Typ **systemd** an und trage ein:

- **SSH-Host:** IP-Adresse oder DNS-Name des Zielgeräts (z. B. `10.0.0.100`).
- **SSH-Benutzer:** `monitor`.
- **SSH-Port:** `22` (oder den tatsächlich konfigurierten Port).
- **Prüfziel / Unit:** Name einer systemd-Unit, z. B. `ssh.service` oder `nginx.service`.

Die Anwendung führt auf dem Zielgerät sinngemäß `systemctl show UNIT --property=ActiveState --value` aus und bewertet den Status `active` als erfolgreich. Es werden keine Dienste gestartet, gestoppt oder verändert.

**Sicherheitsgrenzen der aktuellen manuellen Einrichtung:** Der SSH-Benutzer ist nicht privilegiert, aber der aktuelle Monitoring-Client verwendet einen normalen SSH-Befehl und keinen erzwungenen, auf eine Unit-Whitelist begrenzten Remote-Wrapper. Die Prüfziel-Unit wird als Argument an `systemctl show` übergeben; sie darf keine Shell-Befehle enthalten. Verwende nur vertrauenswürdige Administratoren für die Konfiguration von Prüfungen. Die automatische, eingeschränkte SSH-Ersteinrichtung ist hiervon unabhängig und wird durch diese Anleitung nicht vorausgesetzt.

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
