# Network Monitor

A lightweight, self-hosted network and Linux service monitor for Raspberry Pi, x86 Linux PCs and virtual machines.

> **Initial release / MVP:** Flask web UI, site/device/check definitions, ICMP ping and remote systemd checks over SSH, Telegram alert/recovery messages, authenticated administration, and selective JSON import/export.

## Features

- One dashboard for all sites, devices and monitoring checks.
- Hierarchy: **site → device → one or more checks**.
- Check types: ICMP ping and remote `systemd` unit state over SSH.
- Configurable check interval and consecutive-failure threshold.
- Telegram alerts on a confirmed problem and recovery notifications when the check passes again.
- Admin login, password hashing, CSRF protection and session cookies.
- Export definitions to JSON; import with per-site/device/check selection. Import creates new records and does not overwrite existing definitions.
- SQLite database; no external database server required.
- Runs as a systemd service on common Linux distributions and Raspberry Pi OS.

## Requirements

- Python 3.10 or newer.
- Linux host with `ping`, `ssh` (OpenSSH client) and `git`.
- Network access from the monitoring host to monitored devices.
- For systemd checks: SSH access from the monitoring host to the Linux server and permission to run `systemctl show` for the selected unit.
- Optional: Telegram bot and a private Telegram channel.

## Quick installation

Clone the repository:

```bash
git clone https://github.com/dl1nux/network-monitor.git
cd network-monitor
```

Run the installer (creates a virtual environment, installs dependencies, creates a dedicated service account and installs a systemd unit):

```bash
sudo bash install.sh
```

The installer prints the local URL and service commands. By default the web UI listens on port **8080** on all interfaces.

Open `http://<IP-OF-MONITOR-HOST>:8080`. On first start, the setup page asks you to create the administrator account. Choose a long, unique password.

Useful commands:

```bash
sudo systemctl status network-monitor
sudo journalctl -u network-monitor -f
sudo systemctl restart network-monitor
```

The installer stores the application under `/opt/network-monitor`, its SQLite database and secret key under `/var/lib/network-monitor`, and its environment file under `/etc/network-monitor/network-monitor.env`.

## Telegram setup (private channel)

1. In Telegram, open the verified **@BotFather** account and send `/newbot`.
2. Follow the prompts and copy the bot token. Treat it like a password; never commit it to Git.
3. Create a **private channel** in Telegram (New Message → New Channel → Private).
4. Add the bot to the channel as an administrator with permission to post messages.
5. Obtain the channel ID. One simple method is to temporarily forward a channel post to a bot such as `@userinfobot`; alternatively use Telegram's Bot API `getUpdates` after adding the bot and inspect the `channel_post.chat.id`. Private channel IDs are usually negative numbers beginning with `-100`.
6. In the Network Monitor web UI, open **Settings → Telegram**, enter the token and channel ID, then save. Use **Send test message**.
7. For interactive callback buttons, add your own Telegram numeric user ID to the allowed user IDs setting (comma-separated). This restricts bot actions to explicitly trusted accounts.

**Important:** A private channel is ideal for one-way alerts. The bot's inline buttons can be used to acknowledge an alert or request an immediate check. The application does not execute remote repair commands. If Telegram callback delivery is unavailable, the normal scheduled checks continue to work.

Telegram bot tokens are stored in the local application database. Restrict access to the host and its backups. Rotate the token with BotFather if it is exposed.

## Adding devices and checks

1. Log in and create a site (for example, Office, Workshop or Warehouse).
2. Open that site and add devices with a name, address/IP, type and optional notes.
3. Add one or more checks to a device:
   - **Ping:** target address, interval in seconds and failure threshold.
   - **systemd:** SSH host, SSH user, optional port, unit name and interval. Configure SSH key authentication from the monitoring host to the target first.
4. For SSH, use a dedicated low-privilege account and a dedicated key. Add the target host key to the service account's `known_hosts` file. Do not disable host-key checking. The remote check reads systemd state only; it does not restart services.

Example SSH preparation (run as the service account on the monitoring host):

```bash
ssh-keygen -t ed25519 -f ~/.ssh/network_monitor_ed25519
ssh-copy-id -i ~/.ssh/network_monitor_ed25519.pub monitor@192.0.2.10
ssh monitor@192.0.2.10 'systemctl show nginx.service --property=ActiveState --value'
```

The MVP uses the SSH key available to the service account. If a custom key is needed, configure it in the SSH client config for that host (for example, `~/.ssh/config`) and keep permissions restrictive.

## Import and export

Open **Settings → Backup / Import** to download a JSON export. During import, select the sites, devices and checks you want to add. Import is additive: it creates new records with new IDs and leaves current definitions unchanged. Secrets, passwords, Telegram tokens, event history and user accounts are deliberately excluded from exports.

Keep backups somewhere safe. The export contains infrastructure names, addresses and monitoring configuration, which may be sensitive.

## Security notes

- The first-run setup creates the first administrator. Do not expose port 8080 directly to the public internet.
- Use a VPN or trusted LAN; for remote access put the app behind a reverse proxy with HTTPS.
- Passwords are hashed using Werkzeug's secure password hashing.
- CSRF protection is enabled for forms; session cookies are HTTP-only and SameSite=Lax.
- SSH checks use OpenSSH in batch mode and preserve host-key verification. Use key-based authentication and least-privilege accounts.
- The application does not automatically restart services or make changes to monitored servers.
- Back up `/var/lib/network-monitor` and `/etc/network-monitor/network-monitor.env` securely.

## Configuration

The installer creates `/etc/network-monitor/network-monitor.env`. Common settings:

- `NM_HOST`: bind address (default `0.0.0.0`).
- `NM_PORT`: HTTP port (default `8080`).
- `NM_SECRET_KEY`: Flask session secret (generated by installer).
- `NM_DATABASE`: SQLite path (default `/var/lib/network-monitor/network-monitor.sqlite3`).
- `NM_POLL_SECONDS`: scheduler tick (default `5`).

After changing environment settings:

```bash
sudo systemctl restart network-monitor
```

## Upgrade

```bash
cd /opt/network-monitor
sudo -u network-monitor git pull --ff-only
sudo -u network-monitor /opt/network-monitor/venv/bin/pip install -r requirements.txt
sudo systemctl restart network-monitor
```

Back up the database before upgrading.

## Development

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Set NM_SECRET_KEY and NM_DATABASE in .env or export them
python app.py
```

For production, use the provided systemd service rather than Flask's development server.

## License

This project is released under the **MIT License**. See [LICENSE](LICENSE).

## Current scope

This is an initial implementation. SNMP, Windows service monitoring, Docker container checks, metrics/history charts, multi-user roles and advanced notification routing are planned extensions, not included in this MVP. Contributions and issue reports are welcome.
