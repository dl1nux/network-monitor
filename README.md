# Network Monitor

Ein schlankes, selbst gehostetes Monitoring für Netzwerke und Linux-Dienste. Geeignet für Raspberry Pi, Linux-PCs mit x86-Prozessor und virtuelle Maschinen.

> **Hinweis:** Das Tool wurde mit Unterstützung durch künstlicher Intelligenz erstellt und dient primär privaten Monitoring-Zwecken. Dennoch stelle ich es jedem frei es auszuprobieren, damit zu spielen, zu verwenden oder nach eigenen Bedürfnissen anzupassen.

## Funktionen

- Zentrales Dashboard für alle Standorte, Geräte und Überwachungsprüfungen.
- Hierarchische Struktur: **Standort → Gerät → eine oder mehrere Prüfungen**.
- Unterstützte Prüfarten: ICMP-Ping, Status eines entfernten `systemd`-Dienstes per SSH und SNMPv3-Abfragen mit SHA-1/AES-128 (authPriv).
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

### Fehlerbehebung: Telegram meldet „Nicht autorisiert“

Wenn du in Telegram auf **„Jetzt prüfen“** oder **„Gesehen“** klickst und der Bot mit **„Nicht autorisiert“** antwortet, ist meistens keine erlaubte persönliche Benutzer-ID hinterlegt oder es wurde versehentlich die Kanal-ID eingetragen.

So behebst du das:

1. Öffne Telegram auf deinem normalen PC oder Smartphone und starte [@userinfobot](https://t.me/userinfobot) mit **Start** bzw. `/start`.
2. Lies dort deine persönliche numerische **Telegram User ID** ab. Sie besteht nur aus Ziffern. Ein Benutzername (z. B. `@meinname`) reicht nicht aus.
3. Öffne Network Monitor im Browser und gehe zu **Einstellungen → Telegram**.
4. Trage diese persönliche ID in das Feld **Erlaubte Telegram-Benutzer-IDs** ein und speichere die Einstellungen.
5. Teste die Schaltflächen erneut mit einer neuen Alarmmeldung.

**Wichtig – zwei unterschiedliche IDs:**

- **Chat-/Kanal-ID:** Gehört in das Feld für die Telegram-Zielgruppe, an die Alarmmeldungen gesendet werden. Bei Kanälen ist sie häufig negativ und beginnt beispielsweise mit `-100`.
- **Persönliche Benutzer-ID:** Gehört in das Feld für erlaubte Benutzer-IDs. Sie identifiziert die Person, die eine Inline-Schaltfläche betätigt.

Wenn mehrere Personen die Schaltflächen verwenden dürfen, trage deren persönliche numerische IDs kommasepariert ein, zum Beispiel:

```text
123456789,987654321
```

Trage dort keine Kanal-ID und keinen Telegram-Benutzernamen ein. Nur freigegebene persönliche Benutzer-IDs dürfen die Aktionen auslösen.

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

Die vollständige manuelle Einrichtung – einschließlich der einmaligen Schlüsselerzeugung und der Schritte, die für jeden Client wiederholt werden – ist im folgenden Abschnitt beschrieben: [SSH-Schlüssel manuell einrichten](#ssh-schlüssel-manuell-einrichten-debian--raspberry-pi-os).

## SSH-Schlüssel manuell einrichten (Debian / Raspberry Pi OS)

Network Monitor verbindet sich für Prüfungen vom Typ **systemd** per SSH vom Monitoring-Rechner mit dem Zielgerät. Die Anwendung verwendet den Standard-SSH-Schlüssel des Dienstkontos `network-monitor` und dessen `known_hosts`. Die Verbindung läuft ohne interaktive Passwortabfrage; die Host-Schlüsselprüfung bleibt aktiviert.

**Wichtig: Das Schlüsselpaar wird nur einmal auf dem Monitoring-Rechner erzeugt.** Für jeden weiteren zu überwachenden Client werden nur der öffentliche Schlüssel auf dem Client hinterlegt und dessen eigener Host-Fingerprint auf dem Monitoring-Rechner gespeichert. Es wird ausdrücklich **kein neues Schlüsselpaar pro Client** erzeugt.

Die Anleitung gilt für Debian-basierte Zielsysteme wie Debian und Raspberry Pi OS.

### A. Einmalige Einrichtung auf dem Monitoring-Rechner

Diese Schritte führst du nur einmal aus – auch dann, wenn später viele Clients hinzukommen.

#### 1. SSH-Verzeichnis und Schlüsselpaar anlegen

Die Schlüssel müssen dem Linux-Dienstkonto `network-monitor` gehören. Auf dem Monitoring-Rechner ausführen:

```bash
sudo install -d -o network-monitor -g network-monitor -m 700 /var/lib/network-monitor/.ssh
sudo -u network-monitor -H ssh-keygen -t ed25519 -f /var/lib/network-monitor/.ssh/id_ed25519 -N ""
```

Es entstehen zwei Dateien:

- `/var/lib/network-monitor/.ssh/id_ed25519` – **privater Schlüssel**. Er bleibt ausschließlich auf dem Monitoring-Rechner und darf niemals kopiert oder weitergegeben werden.
- `/var/lib/network-monitor/.ssh/id_ed25519.pub` – **öffentlicher Schlüssel**. Diesen Schlüssel trägst du auf jedem zu überwachenden Client ein.

Der Schlüssel hat kein zusätzliches Passwort, damit der Dienst Prüfungen automatisch ausführen kann. Schütze deshalb den privaten Schlüssel besonders sorgfältig; die Dateirechte des SSH-Verzeichnisses dürfen nicht gelockert werden.

#### 2. Öffentlichen Schlüssel anzeigen

Wenn du einen neuen Client einrichtest, brauchst du den Inhalt der öffentlichen Schlüsseldatei. Du kannst ihn jederzeit so anzeigen:

```bash
sudo cat /var/lib/network-monitor/.ssh/id_ed25519.pub
```

Kopiere die vollständige einzelne Zeile. Nur diese `.pub`-Zeile darf auf die Zielgeräte übertragen werden.

### B. Einrichtung auf jedem zu überwachenden Client

Wiederhole diesen Abschnitt für **jeden** Linux-Client, den du per systemd-Prüfung überwachen möchtest. Ersetze `10.0.0.100` jeweils durch die IP-Adresse oder den DNS-Namen des betreffenden Clients.

#### 1. SSH-Server installieren und aktivieren

Auf dem Zielgerät lokal oder über einen bereits vorhandenen Administrationszugang ausführen:

```bash
sudo apt update
sudo apt install -y openssh-server
sudo systemctl enable --now ssh
sudo systemctl status ssh
```

Der Dienst sollte als `active (running)` angezeigt werden. Stelle sicher, dass der Monitoring-Rechner den SSH-Port erreichen kann (standardmäßig TCP 22).

#### 2. Überwachungsbenutzer anlegen (falls noch nicht vorhanden)

Auf dem Zielgerät:

```bash
id monitor || sudo adduser --disabled-password --gecos "" monitor
```

Der Befehl legt den Benutzer nur an, wenn er noch nicht existiert. Für übliche systemd-Systemdienste genügt ein normaler, nicht privilegierter Benutzer. `systemctl show UNIT --property=ActiveState --value` liest den Status aus und verändert den Dienst nicht. Verwende keine pauschale sudoers-Regel und gib dem Benutzer keine Administratorrechte.

#### 3. Öffentlichen Schlüssel auf diesem Client hinterlegen

Auf dem Monitoring-Rechner den öffentlichen Schlüssel anzeigen (siehe Abschnitt A.2):

```bash
sudo cat /var/lib/network-monitor/.ssh/id_ed25519.pub
```

Auf dem Zielgerät als Administrator zuerst das SSH-Verzeichnis `.ssh` für den Benutzer `monitor` erstellen. Dieses Verzeichnis ist anfangs normalerweise noch nicht vorhanden. Anschließend die Datei `authorized_keys` darin neu anlegen bzw. öffnen:

```bash
sudo install -d -o monitor -g monitor -m 700 /home/monitor/.ssh
sudo nano /home/monitor/.ssh/authorized_keys
```

Der erste Befehl erstellt das Verzeichnis `/home/monitor/.ssh` mit dem richtigen Besitzer und den erforderlichen Rechten. `nano` legt danach die Datei `authorized_keys` an, falls sie noch nicht existiert.

Füge in `authorized_keys` den vollständigen öffentlichen Schlüssel aus Abschnitt A.2 als **eine einzelne Zeile** ein. Danach auf dem Zielgerät die Rechte setzen:

```bash
sudo chown monitor:monitor /home/monitor/.ssh/authorized_keys
sudo chmod 600 /home/monitor/.ssh/authorized_keys
```

Das wiederholst du auf jedem Client mit demselben öffentlichen Schlüssel. Der private Schlüssel wird niemals auf einen Client kopiert.

#### 4. Host-Fingerprint dieses Clients prüfen und speichern

Jeder Client besitzt einen eigenen SSH-Hostschlüssel. Bevor du ihm vom Monitoring-Rechner aus vertraust, vergleiche den Fingerabdruck über einen unabhängigen, vertrauenswürdigen Weg.

Auf dem Zielgerät:

```bash
sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

Auf dem Monitoring-Rechner – die Adresse durch die des gerade eingerichteten Clients ersetzen:

```bash
ssh-keyscan -t ed25519 10.0.0.100 2>/dev/null | ssh-keygen -lf -
```

**Nur wenn beide Fingerabdrücke exakt übereinstimmen**, speichere den Hostschlüssel für das Dienstkonto auf dem Monitoring-Rechner:

```bash
sudo -u network-monitor -H sh -c 'umask 077; ssh-keyscan -H -t ed25519 10.0.0.100 >> /var/lib/network-monitor/.ssh/known_hosts'
sudo chown network-monitor:network-monitor /var/lib/network-monitor/.ssh/known_hosts
sudo chmod 600 /var/lib/network-monitor/.ssh/known_hosts
```

Wiederhole den Fingerprintvergleich und das Speichern für jeden neuen Client. Die Datei `known_hosts` enthält anschließend die Hostschlüssel aller eingerichteten Clients. `ssh-keyscan` allein verifiziert keinen Server – entscheidend ist der vorherige unabhängige Vergleich. Bei abweichenden Fingerprints nicht fortfahren, sondern die Ursache klären.

#### 5. SSH-Verbindung testen

Auf dem Monitoring-Rechner den Hostnamen bzw. die IP des gerade eingerichteten Clients einsetzen:

```bash
sudo -u network-monitor -H ssh -o BatchMode=yes -o StrictHostKeyChecking=yes monitor@10.0.0.100 'systemctl show ssh.service --property=ActiveState --value'
```

Bei Erfolg sollte beispielsweise `active` ausgegeben werden. Schlägt der Test fehl, kontrolliere Benutzername, Netzwerk/Firewall, Dateirechte, `known_hosts` und die SSH-Protokolle auf dem Zielgerät (`sudo journalctl -u ssh`).

#### 6. Prüfung in Network Monitor anlegen

Lege für den Client eine Prüfung vom Typ **systemd** an und trage ein:

- **SSH-Host:** IP-Adresse oder DNS-Name des Clients (z. B. `10.0.0.100`).
- **SSH-Benutzer:** `monitor`.
- **SSH-Port:** `22` (oder den tatsächlich konfigurierten Port).
- **Prüfziel / Unit:** Name einer systemd-Unit, z. B. `ssh.service` oder `nginx.service`.

Die Anwendung führt auf dem Zielgerät sinngemäß `systemctl show UNIT --property=ActiveState --value` aus und bewertet den Status `active` als erfolgreich. Es werden keine Dienste gestartet, gestoppt oder verändert.

### Kurz zusammengefasst

| Aufgabe | Wie oft? |
|---|---|
| SSH-Verzeichnis und Ed25519-Schlüsselpaar auf dem Monitoring-Rechner anlegen | Einmalig |
| Privaten Schlüssel auf dem Monitoring-Rechner behalten | Dauerhaft, einmalig |
| Öffentlichen Schlüssel in `authorized_keys` eintragen | Auf jedem Client |
| Host-Fingerprint vergleichen und in `known_hosts` speichern | Für jeden Client separat |
| SSH-Verbindung testen und systemd-Prüfung anlegen | Für jeden Client |

**Sicherheitsgrenzen der aktuellen manuellen Einrichtung:** Der SSH-Benutzer ist nicht privilegiert, aber der aktuelle Monitoring-Client verwendet einen normalen SSH-Befehl und keinen erzwungenen, auf eine Unit-Whitelist begrenzten Remote-Wrapper. Die Prüfziel-Unit wird als Argument an `systemctl show` übergeben; sie darf keine Shell-Befehle enthalten. Verwende nur vertrauenswürdige Administratoren für die Konfiguration von Prüfungen.

## Import und Export

Öffne **Einstellungen → Sicherung / Import**, um einen JSON-Export herunterzuladen. Beim Import kannst du auswählen, welche Standorte, Geräte und Prüfungen übernommen werden sollen.

Der Import ist ergänzend: Es werden neue Datensätze mit neuen IDs angelegt. Bestehende Definitionen bleiben unverändert. Zugangsdaten, Passwörter, Telegram-Tokens, Ereignisverläufe und Benutzerkonten sind bewusst nicht Bestandteil des Exports.

Bewahre Sicherungskopien an einem sicheren Ort auf. Der Export enthält Namen, Adressen und Monitoring-Konfigurationen deiner Infrastruktur und kann daher vertrauliche Informationen enthalten.

## SNMPv3-Prüfungen (MikroTik und andere Router)

Network Monitor unterstützt SNMPv3-Abfragen mit Authentifizierung und Verschlüsselung (**authPriv**). Es werden ausschließlich SNMP-GET-Abfragen ausgeführt; Network Monitor sendet keine SNMP-SET-Befehle und verändert keine Router-Konfiguration.

### Prüfung in Network Monitor anlegen

1. Lege den Router als Gerät an oder öffne die Geräteeinstellungen eines bestehenden Routers. Als Geräteadresse verwendest du die IP-Adresse, unter der der Router vom Monitoring-Rechner erreichbar ist.
2. Hinterlege im Bereich **SNMPv3-Zugangsdaten** den SNMPv3-Benutzernamen, das Authentifizierungsverfahren sowie Authentifizierungs- und Verschlüsselungs-Passwort. Diese Zugangsdaten werden verschlüsselt einmal pro Gerät gespeichert. Bei späteren Änderungen in den Geräteeinstellungen bleiben die Passwortfelder leer, wenn die gespeicherten Passwörter unverändert bleiben sollen.
3. Wähle **Prüfung anlegen** und als Prüftyp **SNMPv3 (verschlüsselt)**.
4. Trage eine numerische OID ein. Der Standardport ist UDP 161. Die Prüfung verwendet automatisch die am Gerät hinterlegten Zugangsdaten; im Prüfungsformular müssen keine SNMP-Passwörter eingegeben werden.
5. Alle SNMP-Prüfungen desselben Geräts verwenden dieses gemeinsame Profil. Änderungen der Zugangsdaten in den Geräteeinstellungen gelten für sämtliche SNMP-Prüfungen des Geräts.
6. Als Protokolle verwendet Network Monitor das ausgewählte Authentifizierungsverfahren und AES-128 zur Verschlüsselung. Der SNMP-Agent des Routers muss diese Kombination unterstützen.
7. Optional kannst du eine Einheit wie `V`, `°C` oder `%` angeben. Die bekannten MikroTik-Spannungs- und Temperatur-OIDs werden bei Einheit `V` bzw. `°C` automatisch durch 10 geteilt.

SNMPv3-Zugangsdaten werden aus Sicherheitsgründen nicht in JSON-Exporte aufgenommen. Importierte SNMP-Prüfungen werden deshalb zunächst deaktiviert angelegt; hinterlege die Zugangsdaten in den Geräteeinstellungen und aktiviere sie anschließend. Die Passwörter werden mit einem lokalen Fernet-Schlüssel verschlüsselt in SQLite gespeichert. Der Schlüssel liegt im Datenbankverzeichnis als `.snmp-fernet.key` mit Dateirechten 0600. Sichere Datenbank **und** Schlüssel gemeinsam; ohne den Schlüssel können gespeicherte SNMPv3-Passwörter nach einer Wiederherstellung nicht entschlüsselt werden. Schütze das gesamte Datenbankverzeichnis vor unberechtigtem Zugriff.

### MikroTik RouterOS 7 konfigurieren

Die folgenden Befehle auf dem MikroTik-Router in WinBox → Terminal oder per RouterOS-SSH ausführen. Ersetze die Platzhalter durch die tatsächliche IP-Adresse des Monitoring-Rechners und zwei eigene, voneinander unabhängige Passwörter mit mindestens 8 Zeichen.

SNMP aktivieren:

```routeros
/snmp set enabled=yes
```

Eine eigene SNMPv3-Community mit Authentifizierung und Verschlüsselung sowie ausschließlich Lesezugriff anlegen:

```routeros
/snmp community add name=network-monitor \
    addresses=MONITORING_PI_IP/32 \
    security=private \
    authentication-protocol=SHA1 \
    authentication-password="AUTH_PASSWORT" \
    encryption-protocol=AES \
    encryption-password="PRIV_PASSWORT" \
    read-access=yes \
    write-access=no
```

- `MONITORING_PI_IP` durch die Quell-IP ersetzen, von der die SNMP-Pakete tatsächlich beim Router ankommen. Bei Routing/NAT kann das eine andere Adresse als die LAN-IP des Monitoring-Pi sein.
- `AUTH_PASSWORT` und `PRIV_PASSWORT` durch starke, eigene Passwörter ersetzen. Beide müssen mindestens 8 Zeichen lang sein.
- `security=private` erzwingt SNMPv3 mit Authentifizierung und Verschlüsselung (`authPriv`). `write-access=no` verhindert SNMP-Schreibzugriffe.
- Die RouterOS-Benutzergruppe `read` oder die API-Berechtigung eines normalen RouterOS-Benutzers wird für SNMPv3 nicht verwendet. Die SNMPv3-Community ist eine separate Konfiguration.

**Wichtig bei öffentlich erreichbarem HAMNET:** Prüfe die vorhandenen Communities:

```routeros
/snmp community print detail
```

Entferne oder beschränke insbesondere eine ungeschützte Standard-Community `public`, sofern sie nicht ausdrücklich für einen anderen Zweck gebraucht wird. Eine Community mit `security=none` ermöglicht SNMPv1/v2c ohne Verschlüsselung. Entferne sie nur, wenn keine anderen Monitoring-Systeme darauf angewiesen sind:

```routeros
/snmp community remove [find name="public"]
```

Die SNMP-Firewall sollte zusätzlich UDP-Port 161 nur vom Monitoring-Rechner erlauben und andere SNMPv3-Abfragen verwerfen. Bei aktivem IPv6 müssen entsprechende IPv6-Firewallregeln ebenfalls berücksichtigt werden. SNMP-Traps auf UDP 162 sind für die regulären Abfragen von Network Monitor nicht erforderlich.

### MikroTik-Messwerte und OIDs

Die folgenden MikroTik-OIDs sind häufig verfügbar. Die tatsächliche Unterstützung hängt vom Routermodell und der RouterOS-Version ab. Ermittle die OIDs auf dem Zielgerät mit `/system health print oid` und `/system resource print oid`; verlasse dich nicht ungeprüft auf eine OID aus einer anderen Hardwaregeneration.

| Messwert | Häufig verwendete OID | Einheit / Hinweis |
|---|---|---|
| Board-Spannung | `1.3.6.1.4.1.14988.1.1.3.8.0` | 0,1 V; in Network Monitor Einheit `V` eintragen |
| Board-Temperatur | `1.3.6.1.4.1.14988.1.1.3.10.0` | 0,1 °C; Einheit `°C` eintragen |
| CPU-Last | `1.3.6.1.4.1.14988.1.1.3.11.0` | Häufig Prozent; modell-/versionsabhängig prüfen |
| System-Uptime | `1.3.6.1.2.1.1.3.0` | SNMP-Timeticks |

**RB5009 – einzelne Versorgungseingänge überwachen:** Bei RouterOS werden die Health-Sensoren als Tabelle ausgegeben. Mit `/system/health/print oid` erhältst du je Sensor die OIDs für Name, Wert und Typ. Für den RB5009 mit den Health-Indizes 7201 und 7202 lauten die Messwert-OIDs:

- DC-Hohlbuchse (`jack-voltage`): `1.3.6.1.4.1.14988.1.1.3.100.1.3.7201`
- 2-Pin-Eingang (`2pin-voltage`): `1.3.6.1.4.1.14988.1.1.3.100.1.3.7202`

Lege für jeden verwendeten Eingang eine eigene SNMPv3-Prüfung an und wähle den Sensor im Feld **MikroTik RB5009 – Versorgungseingang** aus. Network Monitor trägt die passende OID und die Einheit Volt automatisch ein. Der PoE-Eingang (`poe-in-voltage`, Health-Index 7203, Messwert-OID `1.3.6.1.4.1.14988.1.1.3.100.1.3.7203`) steht ebenfalls als auswählbarer Sensor zur Verfügung. Nicht verwendete Eingänge müssen einfach nicht als Prüfung angelegt werden; so entstehen keine Fehlalarme. Der Mindestwert ist je Prüfung einstellbar und für die RB5009-Auswahl standardmäßig auf **20 V** gesetzt. Bei einer Messung unterhalb dieses Werts wird die Prüfung als fehlgeschlagen gewertet und nach der konfigurierten Anzahl von Fehlversuchen eine Störungsmeldung einschließlich Telegram-Alarm ausgelöst.

Die Sensorindizes können je nach Gerät und RouterOS-Version abweichen. Kontrolliere sie deshalb immer mit `/system/health/print` und `/system/health/print oid`, bevor du eine manuelle OID übernimmst.

### MikroTik-Sensoren automatisch erkennen

Bei MikroTik-Geräten mit gespeicherten SNMPv3-Zugangsdaten kann Network Monitor die verfügbaren Hardware-Sensoren automatisch ermitteln:

1. Öffne in der Geräteübersicht das betreffende MikroTik-Gerät.
2. Klicke auf **Sensoren erkennen**.
3. Network Monitor liest die Tabelle `mtxrGaugeTable` unter `1.3.6.1.4.1.14988.1.1.3.100` per SNMPv3 aus.
4. Angezeigt werden Sensorname, aktueller Messwert, Einheit, Index und die daraus gebildete Messwert-OID.
5. Wähle die gewünschten Sensoren aus und lege sie gemeinsam als einzelne SNMP-Prüfungen an.

Die Erkennung benötigt ausschließlich die am Gerät hinterlegten SNMPv3-Zugangsdaten mit Lesezugriff. Sie verändert keine Router-Konfiguration. Die Zugangsdaten werden weder im Browser angezeigt noch exportiert. Es werden nur vollständige Sensorzeilen übernommen, für die Name, Messwert und Einheit verfügbar sind.

Die Einheiten werden gemäß MikroTik-MIB interpretiert: Celsius, U/min und Status werden direkt übernommen; Dezivolt (`dV`), Deziampere (`dA`) und Dez watt (`dW`) werden für die Anzeige und Auswertung durch zehn geteilt. Für automatisch angelegte Spannungssensoren wird ein Mindestwert von 20 V vorbelegt; passe ihn anschließend in der jeweiligen Prüfung an die Stromversorgung deines Geräts an. Andere Sensoren erhalten keinen automatisch erfundenen Grenzwert.

Die Erkennung nutzt die standardisierte MIKROTIK-MIB-Tabelle. Sie ist daher nicht auf den RB5009 beschränkt; welche Sensoren erscheinen, hängt vom Gerätemodell und der RouterOS-Version ab. Wenn ein Gerät die Tabelle nicht bereitstellt oder SNMP den Zugriff verweigert, kann die Erkennung keine Sensoren anzeigen. Die manuelle OID-Eingabe bleibt für Sonderfälle weiterhin verfügbar.

### Andere Router und SNMP-Agenten

Bei Routern anderer Hersteller ist das Grundprinzip gleich, die Konfigurationsmenüs und Befehle unterscheiden sich jedoch:

1. SNMP-Agent aktivieren.
2. Einen SNMPv3-Benutzer bzw. eine SNMPv3-Zugangskonfiguration mit Sicherheitsstufe **authPriv** anlegen.
3. Das vom Gerät unterstützte Authentifizierungsverfahren (bevorzugt SHA-256 oder stärker; bei RouterOS 7.24.8 ggf. SHA-1) und AES-128 als Verschlüsselung wählen. Network Monitor unterstützt MD5, SHA-1, SHA-224, SHA-256, SHA-384 und SHA-512 als auswählbare Authentifizierungsverfahren sowie AES-128 als Verschlüsselung. SHA-1 ist voreingestellt, damit ältere RouterOS-Versionen wie 7.24.8 direkt funktionieren. Wähle in der Prüfung das stärkste Verfahren, das dein Router unterstützt. In RouterOS 7.24.8 sind in der WinBox-Oberfläche für die Authentifizierung MD5 und SHA1 verfügbar; wähle daher SHA1 und AES.
4. Ausschließlich Lesezugriff erlauben und den Zugriff auf die Quell-IP des Monitoring-Rechners beschränken.
5. UDP 161 in der Geräte-Firewall nur für diesen Monitoring-Rechner freigeben.
6. Die herstellerspezifische OID für den gewünschten Messwert ermitteln und in Network Monitor eintragen.

Die MikroTik-CLI-Befehle sind nicht auf andere Hersteller übertragbar. Bei manchen Geräten heißen SNMPv3-Benutzer, Views und Gruppen anders. Verwende die jeweilige Herstellerdokumentation. Wenn ein Router keines der angebotenen Authentifizierungsverfahren oder AES-128 nicht unterstützt, kann Network Monitor ihn mit dieser Kombination nicht abfragen.

### SNMPv3 testen und Fehler beheben

- Prüfe, ob UDP 161 vom Monitoring-Rechner zum Router erreichbar ist.
- Prüfe Benutzername, Authentifizierungs- und Verschlüsselungs-Passwort sowie die aktivierten Algorithmen.
- Prüfe, ob die Router-Community die tatsächliche Quell-IP des Monitoring-Rechners zulässt.
- Prüfe die OID direkt am Router bzw. mit einem separaten SNMPv3-Testwerkzeug.
- Ein Timeout bedeutet häufig, dass die Firewall, die Quell-IP-Freigabe oder die SNMPv3-Zugangsdaten nicht passen.

Offizielle MikroTik-Dokumentation: [SNMP in RouterOS](https://manual.mikrotik.com/docs/diagnostics-monitoring-and-troubleshooting/snmp/).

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

#### Lokale Caddy-CA auf dem Monitoring-Rechner vertrauen

Bei `tls internal` erzeugt Caddy eine eigene lokale Zertifizierungsstelle. Der Caddy-Dienst läuft aus Sicherheitsgründen als unprivilegierter Benutzer `caddy` und darf den System-Zertifikatsspeicher nicht selbst verändern. Deshalb kann beim ersten Laden der Konfiguration eine Meldung wie `caddy : user NOT in sudoers` bzw. `failed to install root certificate` im Journal erscheinen. **Das ist erwartbar und kein Grund, den Benutzer `caddy` in die sudoers-Datei aufzunehmen.** Das Serverzertifikat kann trotzdem bereits erfolgreich ausgestellt worden sein.

Nachdem Caddy die Konfiguration geladen und das Zertifikat erzeugt hat, installiere die lokale CA auf dem **Monitoring-Rechner** mit dem dafür vorgesehenen Caddy-Befehl:

```bash
sudo caddy trust
```

Der Befehl benötigt Root-Rechte und installiert das Root-Zertifikat in die lokalen Trust Stores. Er fragt die laufende Caddy-Instanz über deren lokale Admin-API ab. Die Admin-API (standardmäßig Port 2019) darf dafür nicht im Netzwerk freigegeben werden.

#### Root-Zertifikat auf den zugreifenden PCs installieren

Das Vertrauen auf dem Monitoring-Rechner allein reicht nicht: **Jeder PC, jedes Smartphone und jedes andere Gerät, das die Weboberfläche aufruft, muss der Caddy-CA ebenfalls vertrauen.** Das gilt besonders bei einem internen Zertifikat für eine IP-Adresse oder einen HAMNET-DNS-Namen.

Das öffentliche Root-Zertifikat liegt bei der Paketinstallation üblicherweise hier:

```text
/var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt
```

Kopiere es auf dem **Monitoring-Rechner** zunächst an einen für den normalen Benutzer lesbaren Ort:

```bash
sudo install -m 0644 -o pi -g pi /var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt /home/pi/caddy-local-root.crt
```

Ersetze `pi` bei Bedarf durch deinen tatsächlichen Linux-Benutzernamen. Übertrage anschließend `/home/pi/caddy-local-root.crt` sicher auf den **normalen PC**, zum Beispiel mit WinSCP oder SCP. Installiere die Datei dort als vertrauenswürdige Stammzertifizierungsstelle (unter Windows im Zertifikatsspeicher **Vertrauenswürdige Stammzertifizierungsstellen**; unter Linux im System-CA-Speicher). Firefox und manche andere Browser verwalten eigene Zertifikatsspeicher; importiere die CA dort bei Bedarf zusätzlich.

Rufe die Weboberfläche anschließend exakt mit dem Hostnamen oder der IP-Adresse auf, für die Caddy das Zertifikat ausgestellt hat. Bei einer IP-Adresse muss dieselbe IP im Caddyfile stehen wie in der Browser-Adresse.

**Sicherheit:** Verteile ausschließlich `root.crt`, niemals `root.key` oder andere private Schlüssel aus dem Caddy-Datenverzeichnis. Die Root-CA ist eine Vertrauenswurzel: Installiere sie nur auf eigenen, vertrauenswürdigen Geräten. Caddy muss Schreibzugriff auf sein Datenverzeichnis behalten; sichere dieses Verzeichnis entsprechend.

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

## Vollständige Deinstallation

Die Deinstallation besteht aus zwei Teilen: zuerst wird Network Monitor auf dem **Monitoring-Rechner** entfernt, danach werden auf den **überwachten Linux-Clients** die eigens für Network Monitor eingerichteten SSH-Zugänge entfernt.

> **Achtung – endgültige Löschung:** Die folgenden Schritte löschen die lokale Datenbank, Konfiguration, Schlüssel und Sicherungen von Network Monitor. Exportiere vorher bei Bedarf deine Standort-/Geräte-/Prüfungsdefinitionen und sichere die Datenbank. Führe die Befehle nur aus, wenn du Network Monitor wirklich vollständig entfernen möchtest.

### 1. Network Monitor auf dem Monitoring-Rechner entfernen

Per SSH am Raspberry Pi bzw. Linux-Monitoring-Rechner anmelden und den Dienst stoppen sowie deaktivieren:

```bash
sudo systemctl disable --now network-monitor
```

Danach die systemd-Dienstdatei entfernen und systemd neu laden:

```bash
sudo rm -f /etc/systemd/system/network-monitor.service
sudo systemctl daemon-reload
sudo systemctl reset-failed network-monitor
```

Anschließend Programm, Daten, Konfiguration und den Dienstbenutzer entfernen:

```bash
sudo rm -rf /opt/network-monitor
sudo rm -rf /var/lib/network-monitor
sudo rm -rf /etc/network-monitor
sudo userdel network-monitor
```

Damit werden insbesondere gelöscht:

- Programmdateien und Python-Umgebung unter `/opt/network-monitor`.
- SQLite-Datenbank, Ereignis-/Aktivitätsprotokolle, Datenbanksicherungen und der geheime Anwendungsschlüssel unter `/var/lib/network-monitor`.
- Der private SSH-Schlüssel `id_ed25519`, der öffentliche Schlüssel und die `known_hosts`-Datei unter `/var/lib/network-monitor/.ssh`.
- Die Konfiguration einschließlich Telegram-Bot-Token unter `/etc/network-monitor`.
- Das Linux-Dienstkonto `network-monitor`.

Prüfe anschließend, ob der Dienst entfernt wurde:

```bash
systemctl status network-monitor
```

Die Meldung `Unit network-monitor.service could not be found` ist in diesem Fall erwartet.

**Nicht automatisch entfernte Komponenten:** Die bei der Installation eventuell zusätzlich installierten Systempakete (`git`, Python, `ping`/iputils und OpenSSH-Client) werden absichtlich nicht deinstalliert. Sie können von anderen Programmen benötigt werden. Auch eine separat eingerichtete Firewall-Regel für TCP-Port 8080 wird nicht automatisch entfernt; lösche eine solche Regel bei Bedarf gezielt mit dem von dir verwendeten Firewall-Werkzeug.

Wenn du Caddy oder einen anderen Reverse Proxy ausschließlich für Network Monitor eingerichtet hast, entferne dessen separate Konfiguration und Dienste ebenfalls gezielt. Teile sich der Proxy andere Websites oder Anwendungen, darfst du ihn nicht komplett deinstallieren.

### 2. SSH-Zugang auf jedem überwachten Client entfernen

Diese Schritte führst du auf **jedem Linux-Client** aus, auf dem du den SSH-Zugang für Network Monitor eingerichtet hast. Melde dich dort per SSH mit einem Administratorkonto an.

#### Benutzer `monitor` entfernen

Der Einrichtungsassistent und die manuelle Anleitung verwenden den Benutzer `monitor`. Wenn dieser Benutzer ausschließlich für Network Monitor angelegt wurde, entferne ihn samt Home-Verzeichnis:

```bash
sudo userdel --remove monitor
```

Dadurch werden auch `/home/monitor/.ssh/authorized_keys` und der dort hinterlegte öffentliche Schlüssel entfernt.

**Wichtig:** Verwende den Befehl nur, wenn der Benutzer `monitor` nicht für andere Anwendungen oder administrative Aufgaben gebraucht wird. Enthält das Konto noch benötigte Dateien oder wird es anderweitig verwendet, lösche stattdessen nur den Network-Monitor-Schlüssel aus `/home/monitor/.ssh/authorized_keys`. Entferne dabei ausschließlich die passende öffentliche Schlüsselzeile und lasse andere Schlüssel stehen.

Prüfe, ob der Benutzer noch existiert:

```bash
id monitor
```

Die Meldung, dass kein solcher Benutzer existiert, ist nach erfolgreicher Entfernung erwartet. Prüfe außerdem, ob noch eine gleichnamige Gruppe vorhanden ist:

```bash
getent group monitor
```

Nur wenn diese Gruppe noch existiert und von keinem anderen Konto oder Dienst verwendet wird, kannst du sie entfernen:

```bash
sudo groupdel monitor
```

#### SSH-Server nur bei Bedarf deinstallieren

Network Monitor installiert auf den Clients keinen SSH-Server automatisch; der SSH-Server wurde gegebenenfalls im Rahmen der Client-Einrichtung installiert. **Deinstalliere ihn nur, wenn kein anderer Administrator und kein anderer Dienst mehr SSH benötigt.**

Auf Debian / Raspberry Pi OS kannst du ihn andernfalls lediglich deaktivieren:

```bash
sudo systemctl disable --now ssh
```

Wenn du sicher bist, dass OpenSSH-Server nicht mehr gebraucht wird, kannst du das Paket zusätzlich entfernen:

```bash
sudo apt remove openssh-server
```

Die Paketentfernung ist optional. Sie ist nicht erforderlich, um den Network-Monitor-Benutzer und dessen Schlüssel zu entfernen.

### 3. Alternative: Nur einen einzelnen Client aus der Überwachung entfernen

Wenn Network Monitor weiterbetrieben wird und lediglich ein bestimmter Client nicht mehr überwacht werden soll:

1. Lösche in der Weboberfläche zuerst alle Prüfungen des betreffenden Geräts und danach das Gerät selbst.
2. Entferne auf dem Client den eigens dafür eingerichteten Benutzer `monitor` samt Home-Verzeichnis – aber nur, wenn er ausschließlich dafür verwendet wurde (siehe Abschnitt 2).
3. Entferne auf dem Monitoring-Rechner den Hostschlüssel dieses Clients aus der Datei `known_hosts`, damit kein veralteter Eintrag zurückbleibt. Bei Standardport 22:

   ```bash
   sudo -u network-monitor -H ssh-keygen -R CLIENT-HOSTNAME -f /var/lib/network-monitor/.ssh/known_hosts
   ```

   Bei einem abweichenden SSH-Port, zum Beispiel 2222:

   ```bash
   sudo -u network-monitor -H ssh-keygen -R '[CLIENT-HOSTNAME]:2222' -f /var/lib/network-monitor/.ssh/known_hosts
   ```

   Ersetze `CLIENT-HOSTNAME` durch exakt den Hostnamen oder die IP-Adresse, die in der Prüfung als SSH-Host eingetragen war. Wenn du denselben Host unter mehreren Namen oder IP-Adressen eingetragen hast, entferne die entsprechenden Einträge ebenfalls.

Der private SSH-Schlüssel des Monitoring-Rechners wird bei dieser Variante **nicht** gelöscht, weil er möglicherweise weiterhin für andere Clients verwendet wird.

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

- Überwachung von Windows-Diensten
- Überwachung von Docker-Containern
- Messwert- und Ereignisverläufe mit Diagrammen
- Mehrere Benutzerrollen
- Erweiterte Regeln für die Benachrichtigung

Beiträge, Verbesserungsvorschläge und Fehlermeldungen sind willkommen.


## MikroTik-WLAN-RSSI überwachen

Für RSSI-Prüfungen wird die RouterOS-API verwendet. Das Gerät benötigt einen API-Benutzer mit ausschließlich lesenden Rechten und dem API-Recht. Beispiel für RouterOS (Zugriff auf die IP des Monitoring-Pi beschränken):

```routeros
/user group add name=monitoring policy=read,api
/user add name=monitoring group=monitoring address=MONITORING-IP
/ip service set api disabled=no port=8728
```

Im Network Monitor werden Benutzername und Passwort unter **Gerät bearbeiten → MikroTik API-Zugangsdaten** hinterlegt. Standard ist TCP 8728. Wenn RouterOS-API-TLS eingerichtet ist, kann TLS und üblicherweise Port 8729 aktiviert werden. Firewall-Regeln sollten den Zugriff auf die IP des Monitoring-Pi begrenzen. API-Zugangsdaten werden verschlüsselt gespeichert.

Danach eine Prüfung vom Typ **MikroTik WLAN / RSSI** anlegen. Als Ziel wird die MAC-Adresse der WLAN-Gegenstelle eingetragen, wie sie in der Registrierungstabelle des MikroTik erscheint. Die Prüfung unterstützt klassisches Wireless (`/interface wireless registration-table`) und das neuere WiFi-Paket (`/interface wifi registration-table`). Wenn die MAC-Adresse nicht mehr registriert ist, schlägt die Prüfung fehl und löst nach der eingestellten Anzahl Fehlversuche einen Alarm aus. Optional kann ein RSSI-Grenzwert in dBm festgelegt werden, z. B. Unterschreitung von `-80` dBm.

Die API-Abfrage ist lesend; Network Monitor ändert keine Router-Konfiguration. Der RSSI-Wert wird aus dem vom Router gemeldeten Signal-Feld übernommen. Für eine Funkstrecke müssen die Gegenstellen separat auf beiden MikroTik-Routern überwacht werden, wenn beide Empfangsrichtungen benötigt werden.


### MikroTik-API: passwortloser Benutzer und Gegenstellenerkennung

Der API-Benutzer ist standardmäßig **monitoring**. Ein Passwort ist nicht zwingend erforderlich: HamnetMonitoring verwendet in seiner Release-Konfiguration ausdrücklich `User: monitoring` und ein leeres `Password`. Deshalb kann Network Monitor ein leeres API-Passwort speichern und verwenden. Ein vorhandenes Passwort bleibt erhalten, wenn das Passwortfeld beim Bearbeiten leer bleibt.

Im RouterOS-Gerät muss der Benutzer existieren und die API-Berechtigung besitzen. Für einen passwortlosen Benutzer kann beispielsweise (RouterOS-Terminal) verwendet werden:

```routeros
/user group add name=monitoring policy=read,api
/user add name=monitoring group=monitoring password=""
/ip service set api disabled=no port=8728
```

Die genaue RouterOS-Syntax kann je nach Version abweichen. Beschränke den API-Dienst unbedingt per Firewall auf die IP des Monitoring-Pi; ein passwortloser API-Benutzer darf niemals aus nicht vertrauenswürdigen Netzen erreichbar sein. Wenn möglich, verwende API-TLS.

Unter **Gerät bearbeiten → MikroTik API-Zugangsdaten** gibt es den Button **API-Verbindung testen**. In der RSSI-Prüfung können die aktuell registrierten WLAN-Gegenstellen über **WLAN-Gegenstellen laden** abgefragt und per MAC-Adresse ausgewählt werden.
