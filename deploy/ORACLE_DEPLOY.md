# Deploying CLOUD9 KENYA on Oracle Cloud Always Free

This is the production runbook for the Django shop. It targets the cheapest
working stack for Django, PostgreSQL, uploads, HTTPS and WhatsApp checkout:

```text
customer
   │  HTTPS (Let's Encrypt certificate on the VM)
   ▼
Oracle Cloud Always Free VM (Ubuntu)
   ├── Nginx ── TLS, static files, media, rate limits
   ├── Gunicorn ── Django app on 127.0.0.1:8001
   ├── PostgreSQL ── orders, accounts, products
   └── /srv/cloud9/media ── uploaded profile pictures
          │
          └── nightly backups ── Cloudflare R2 (off-box)
```

There is **no CDN or proxy in front**. Nginx terminates TLS itself with a free
Let's Encrypt certificate, so the public IP of the VM is reachable directly.
Section 11 lists the compensating controls.

## Cost and limits

| Piece | Plan used | Notes |
|---|---|---|
| Oracle Cloud VM | Always Free Ampere A1 + 200 GB block storage | App, database and media live here |
| Domain | **free subdomain** (`cloud9ke.qd.je`) | DigitalPlat; you do not own the suffix |
| TLS | Let's Encrypt | Free, renews automatically via `certbot.timer` |
| Cloudflare R2 | 10 GB storage/month, no egress fees | Backup copies only, not live media |
| Brevo | 9,000 emails/month, 300/day | Password resets and account notices |
| UptimeRobot | 50 monitors, 5-minute checks | Availability alerts |
| healthchecks.io | 20 checks | Alerts if nightly backups stop |

Free-tier terms change. Check current limits before relying on them.

**Why a free subdomain:** Cloudflare refuses to onboard domains under free
subdomain services (they sit in the Public Suffix List's *private* section), so
the earlier Cloudflare design is not usable without a real domain. DigitalPlat
plus Let's Encrypt keeps the whole deployment at zero recurring cost.

**One Let's Encrypt caveat for `qd.je`:** Let's Encrypt rate-limits certificates
per *registered* domain, and `qd.je` is not in the Public Suffix List. Every
`*.qd.je` name therefore shares one bucket (50 certificates per 7 days). If
issuance fails with *too many certificates already issued for qd.je*, register
`cloud9kenya.dpdns.org` instead (`dpdns.org` **is** listed, so each name gets its
own bucket), point the `A` records at the same IP, and re-run `tls-setup.sh`
with `DOMAIN=cloud9kenya.dpdns.org` and the matching values in the env file.
`live/` certificate folders are per-domain, so both can coexist.

**Upgrade path:** when you buy a real domain (for example `cloud9.co.ke`), the
same steps work. `deploy/nginx.conf` contains the `__DOMAIN__` placeholder, so
you only change `DOMAIN` when running `tls-setup.sh`, update the host/URL values
in `/etc/cloud9/cloud9.env`, and re-run `tls-setup.sh`.

**Why media stays on the VM:** the Always Free block volume is 200 GB, which is
plenty for profile pictures. R2 is used for off-box backups instead. If media
ever outgrows the disk, move it to R2 then.

## What you need before starting

- An Oracle Cloud account with an Always Free VM (Ubuntu 24.04, Ampere A1).
- A free DigitalPlat account and a GitHub account (used to unlock the free
  domain slot).
- SSH access to the VM (`ubuntu@<public-ip>` and your private key).
- Green API `idInstance` and `apiTokenInstance` for WhatsApp order alerts.
- A Brevo account for password-reset email.
- A Cloudflare R2 bucket and API token for backups (recommended).
- About 45–90 minutes. Oracle ARM capacity can be temporarily unavailable; try
  another availability domain or region if the shape cannot be created.

Do not paste real secrets into chat or commit them. Put them directly in
`/etc/cloud9/cloud9.env` on the server.

## Deployment files

| File | Purpose |
|---|---|
| `deploy/oracle-setup.sh` | One-time VM bootstrap: packages, PostgreSQL, secrets, virtualenv, fail2ban |
| `deploy/tls-setup.sh` | Obtain the Let's Encrypt certificate, render and install the Nginx site |
| `deploy/deploy.sh` | Upload a release from your machine and apply it on the server |
| `deploy/server-update.sh` | Server-side half of a deploy: check, pip, migrate, static, restart |
| `deploy/nginx.conf` | Nginx site template (`__DOMAIN__` filled in by `tls-setup.sh`): TLS, rate limits, static and media |
| `deploy/cloud9.service` | Gunicorn systemd unit |
| `deploy/backup.sh` | Nightly database + media backup, R2 upload, healthcheck ping |
| `deploy/restore.sh` | Validated restore of a database dump and optional media archive |
| `deploy/preflight.sh` | Post-deploy/post-restore production checks |
| `deploy/rclone-r2.conf.example` | R2 backup remote template |

---

## 1. Create the Oracle VM

In the Oracle Cloud console:

1. **Compute → Instances → Create instance.**
2. Image: **Ubuntu 24.04** (or the current Ubuntu LTS).
3. Shape: an **Always Free eligible Ampere A1** (Arm) shape. 2 OCPU / 12 GB is
   more than enough for this shop; smaller is fine.
4. Boot/block volume: 50–100 GB is enough; the free allowance goes up to 200 GB.
5. Networking: assign a public IPv4 address. Keep the default VCN.
6. Add your SSH public key.
7. Create the instance and note the public IP.

Open the VCN **Security List** (or NSG) and allow ingress:

| Port | Source | Why |
|---|---|---|
| 22/TCP | Your IP only | SSH |
| 80/TCP | `0.0.0.0/0` | HTTP redirect and Let's Encrypt renewal |
| 443/TCP | `0.0.0.0/0` | HTTPS |

Ports 80/443 must be open to the world now: Let's Encrypt validates over port 80
and customers connect directly.

Connect:

```sh
ssh -i ~/.ssh/cloud9 ubuntu@YOUR_SERVER_IP
```

If the OS firewall also blocks 80/443, open them. On Oracle's Ubuntu images this
is usually iptables:

```sh
sudo iptables -L INPUT -n --line-numbers
# If 80/443 are not accepted:
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo netfilter-persistent save
```

> Oracle may reclaim Always Free instances that stay idle. A live shop with
> regular traffic normally counts as active, but keep monitoring and backups so
> a reclaim is recoverable.

## 2. Register the free domain and point it at the VM

Register at [domain.digitalplat.org](https://domain.digitalplat.org):

1. Create an account and verify your email.
2. Sign in with GitHub and star
   [DigitalPlatDev/FreeDomain](https://github.com/DigitalPlatDev/FreeDomain) to
   unlock the free registration slot, then verify the star in the dashboard.
3. Register **`cloud9ke`** under **`.qd.je`**, which gives
   **`cloud9ke.qd.je`**. Availability is shown before you confirm.
4. Delegation mode: **DigitalPlat DNS** (not external nameservers). The
   registered domain already uses `dns1.digitalplat.org` and
   `dns2.digitalplat.org`, so no nameserver change is needed.
5. In the domain's **DNS records** panel, add:

| Type | Name | Value | TTL |
|---|---|---|---|
| `A` | `@` | `YOUR_SERVER_IP` | 3600 |
| `A` | `www` | `YOUR_SERVER_IP` | 3600 |

Do not add `https://`, a port number, or a path as the value — only the IP. Do
not add `AAAA` records unless the VM really has a public IPv6 address, and leave
`CAA` empty: Let's Encrypt is then allowed to issue the certificate.

Verify before continuing. The authoritative servers are
`dns1.digitalplat.org` and `dns2.digitalplat.org`:

```sh
dig +short A cloud9ke.qd.je @dns1.digitalplat.org
dig +short A www.cloud9ke.qd.je @dns1.digitalplat.org
```

Both must print `YOUR_SERVER_IP`. Public resolvers can lag by minutes to hours;
Let's Encrypt will fail until they agree, so wait if needed.

> The suffix is not yours. DigitalPlat can change or withdraw it. Keep the
> deployment portable (this runbook and `deploy/`) so moving to a paid domain is
> a configuration change, not a rewrite.

## 3. Copy the project to the server

Run this **from the project directory on your computer/phone**, not on the
server. It excludes local secrets, the local database and test media:

```sh
tar -czf - \
  --exclude='.venv' \
  --exclude='db.sqlite3' \
  --exclude='*.sqlite3' \
  --exclude='media' \
  --exclude='staticfiles' \
  --exclude='.local-credentials.txt' \
  --exclude='.env' \
  --exclude='__pycache__' \
  --exclude='*.pyc' \
  --exclude='*.log' \
  . | ssh -i ~/.ssh/cloud9 ubuntu@YOUR_SERVER_IP \
  'sudo mkdir -p /srv/cloud9 && sudo tar -xzf - -C /srv/cloud9 && sudo chown -R ubuntu:ubuntu /srv/cloud9'
```

Never copy `.local-credentials.txt`, the local `db.sqlite3`, or local test
uploads to production.

## 4. Bootstrap the server

```sh
ssh -i ~/.ssh/cloud9 ubuntu@YOUR_SERVER_IP
cd /srv/cloud9
sudo bash deploy/oracle-setup.sh
```

The script installs Python, Nginx, PostgreSQL, certbot, fail2ban, rclone and
curl, creates the `cloud9` database and role, generates `DJANGO_SECRET_KEY` and
a database password in `/etc/cloud9/cloud9.env`, prepares
`/var/www/certbot`, enables the fail2ban SSH jail, turns on unattended security
updates and builds `/srv/cloud9/.venv`.

## 5. Fill in the environment file

```sh
sudo nano /etc/cloud9/cloud9.env
```

The generated file already has a strong secret and database password. Set:

- `DJANGO_ALLOWED_HOSTS=cloud9ke.qd.je,www.cloud9ke.qd.je,127.0.0.1,localhost`
- `CSRF_TRUSTED_ORIGINS=https://cloud9ke.qd.je,https://www.cloud9ke.qd.je`
- `SITE_URL=https://cloud9ke.qd.je`
- `GREENAPI_ID_INSTANCE`, `GREENAPI_API_TOKEN`, `WHATSAPP_ALERT_TO`
- `EMAIL_HOST_USER` and `EMAIL_HOST_PASSWORD` (Brevo SMTP key)
- `RCLONE_REMOTE=r2:cloud9-backups` after section 8

Keep the file root-owned and mode `600`. Systemd reads it as root before
dropping to `www-data`, so the app does not need to read it itself.

## 6. Migrate, seed and create the admin

```sh
cd /srv/cloud9
set -a; . /etc/cloud9/cloud9.env; set +a
.venv/bin/python manage.py migrate
.venv/bin/python manage.py collectstatic --noinput
.venv/bin/python manage.py createsuperuser
.venv/bin/python manage.py import_cloud9
sudo chown -R www-data:www-data /srv/cloud9/staticfiles /srv/cloud9/media
```

`import_cloud9` downloads the current Cloud9 catalog and photos. Check the
result at `/admin-panel/` after the app is running.

Run the production checks:

```sh
.venv/bin/python manage.py check
.venv/bin/python manage.py check --deploy
```

`check --deploy` may warn about HSTS subdomains/preload. That is intentional
until every hostname is HTTPS-only.

## 7. Start Gunicorn, get TLS and install Nginx

```sh
sudo cp deploy/cloud9.service /etc/systemd/system/cloud9.service
sudo systemctl daemon-reload
sudo systemctl enable --now cloud9
sudo systemctl status cloud9
curl -H 'Host: cloud9ke.qd.je' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8001/health/
```

With DNS already pointing at the VM, request the certificate and install the
site in one step:

```sh
sudo DOMAIN=cloud9ke.qd.je \
     LETSENCRYPT_EMAIL=YOUR_EMAIL \
     bash /srv/cloud9/deploy/tls-setup.sh
```

`tls-setup.sh`:

- serves the HTTP-01 challenge from `/var/www/certbot` on port 80;
- runs `certbot certonly --webroot` for `cloud9ke.qd.je` and
  `www.cloud9ke.qd.je`;
- installs `deploy/nginx.conf` as `/etc/nginx/sites-available/cloud9` if it is
  not there yet;
- enables it, disables the default site and reloads Nginx;
- installs a renewal hook that reloads Nginx after every renewal.

`certbot.timer` renews the certificate automatically. Verify:

```sh
curl -I https://cloud9ke.qd.je/
curl https://cloud9ke.qd.je/health/
sudo certbot certificates
```

The first response should be `HTTP/2 302` (the age gate) and the health endpoint
should return `{"status": "ok"}`.

Once both hostnames work over HTTPS, raise HSTS in `.env.example`-style env and
in `deploy/nginx.conf` from `max-age=3600` to `max-age=31536000`, then reload
Nginx and restart the service.

## 8. Backups to Cloudflare R2

Create a private R2 bucket named `cloud9-backups`, then create an R2 API token
with **Object Read & Write** limited to that bucket. R2 does not need a
Cloudflare DNS zone, so this works with the free subdomain.

On the server, install the rclone template directly to root's config and fill
it in there, so secrets never end up back in the project directory:

```sh
sudo install -d -m 700 /root/.config/rclone
sudo install -m 600 /srv/cloud9/deploy/rclone-r2.conf.example /root/.config/rclone/rclone.conf
sudo nano /root/.config/rclone/rclone.conf
# Fill in access_key_id, secret_access_key and the account ID endpoint.
sudo rclone lsd r2:
```

Set `RCLONE_REMOTE=r2:cloud9-backups` in `/etc/cloud9/cloud9.env`.

Install and test the backup script:

```sh
sudo install -m 755 deploy/backup.sh /usr/local/sbin/cloud9-backup
sudo /usr/local/sbin/cloud9-backup
```

Create `/etc/cron.d/cloud9` (this format includes the `root` user column):

```sh
sudo tee /etc/cron.d/cloud9 >/dev/null <<'EOF'
SHELL=/bin/sh
PATH=/usr/local/sbin:/usr/local/bin:/sbin:/bin:/usr/sbin:/usr/bin
MAILTO=""
15 2 * * * root /usr/local/sbin/cloud9-backup >> /var/log/cloud9-backup.log 2>&1
EOF
sudo chmod 644 /etc/cron.d/cloud9
```

Do not paste that line into `crontab -e` as-is; user crontabs do not have a user
column.

The backup script dumps PostgreSQL, archives `media/`, keeps 14 days locally,
copies each run to R2, and prunes old remote copies. A configured remote that
fails makes the job fail, so monitoring notices.

The backup does **not** include `/etc/cloud9/cloud9.env` or
`/root/.config/rclone/rclone.conf`, because they contain secrets. Keep a copy of
those two files in a password manager so a replacement server can be rebuilt.

**Test a restore before launch.** The restore script is interactive unless
`--yes` is passed, takes its own safety backup first, and validates the dump
before stopping the app:

```sh
sudo deploy/restore.sh --db /var/backups/cloud9/db-TIMESTAMP.dump
```

To test into a scratch database instead of replacing the live one, copy the dump
somewhere `postgres` can read it (the backup directory is root-only):

```sh
sudo install -m 600 -o postgres -g postgres \
  /var/backups/cloud9/db-TIMESTAMP.dump /tmp/cloud9-test.dump
sudo -u postgres createdb cloud9_restore
sudo -u postgres pg_restore --dbname=cloud9_restore /tmp/cloud9-test.dump
sudo -u postgres dropdb cloud9_restore
rm -f /tmp/cloud9-test.dump
```

Also test extracting a media archive into a temporary directory.

## 9. Email through Brevo

1. In Brevo, add `cloud9ke.qd.je` as a sender domain and publish the
   DKIM/SPF records it gives you in the DigitalPlat DNS panel.
2. Create an SMTP key.
3. Put the Brevo login in `EMAIL_HOST_USER` and the SMTP key in
   `EMAIL_HOST_PASSWORD`. Keep `EMAIL_HOST=smtp-relay.brevo.com`,
   `EMAIL_PORT=587`, `EMAIL_USE_TLS=1`.
4. Restart and send a test:

```sh
sudo systemctl restart cloud9
cd /srv/cloud9
set -a; . /etc/cloud9/cloud9.env; set +a
.venv/bin/python manage.py shell -c \
  "from django.core.mail import send_mail; send_mail('CLOUD9 KENYA test', 'Email works.', 'orders@cloud9ke.qd.je', ['YOUR_EMAIL'])"
```

Then test the real password-reset page at `/password-reset/`.

Free-subdomain senders are more likely to land in spam than a paid domain, so
tell customers to check spam. Password reset is the only email the shop sends.

## 10. Monitoring and alerts

- **UptimeRobot**: HTTP(s) monitor for `https://cloud9ke.qd.je/health/`,
  5-minute interval, keyword `"status": "ok"`. Alert by email/WhatsApp if
  available.
- **healthchecks.io**: create a check, put its ping URL in `HEALTHCHECK_URL` in
  `/etc/cloud9/cloud9.env`. The backup script pings it only after success.
- **WhatsApp order alerts**: run
  `.venv/bin/python manage.py send_test_whatsapp_alert` and place a test order.
- **Certificate**: `sudo certbot certificates` should show more than 30 days
  remaining; `systemctl status certbot.timer` should be active.

## 11. Security checklist

- [ ] Gunicorn listens on `127.0.0.1:8001` only.
- [ ] Oracle security list exposes only 22, 80 and 443.
- [ ] SSH uses keys; password login is disabled.
- [ ] `/etc/cloud9/cloud9.env` is root-owned and mode `600`.
- [ ] `manage.py check --deploy` shows no unexpected warnings.
- [ ] HTTPS works for both hostnames and HTTP redirects to HTTPS.
- [ ] HSTS is raised to one year after both hostnames are confirmed.
- [ ] `certbot.timer` is active and a renewal has been tested:
      `sudo certbot renew --dry-run`.
- [ ] fail2ban's `sshd` jail is active.
- [ ] Unattended security upgrades are enabled.
- [ ] Nightly backups reach R2, and a restore has been tested.
- [ ] `DJANGO_DEBUG=0` and `DJANGO_SECURE=1`.
- [ ] The local `.local-credentials.txt`, `db.sqlite3` and test media were not
      uploaded.
- [ ] `sudo /srv/cloud9/deploy/preflight.sh` exits with zero failures.

Because the VM is directly reachable, also consider:

- **Snapshots**: take an Oracle boot-volume backup before big changes.
- **Nginx rate limits**: already on (`cloud9_general` 20 r/s,
  `cloud9_auth` 30 r/min).
- **Django throttling**: database-backed login lockout, 5 tries per
  username/IP and 20 per IP.
- If abuse becomes a problem, a paid domain plus Cloudflare Free is the cheapest
  upgrade — the app itself does not change.

## 12. Updating the shop

From the project directory on your computer, after the first bootstrap:

```sh
SERVER=ubuntu@YOUR_SERVER_IP SSH_KEY=~/.ssh/cloud9 ./deploy/deploy.sh
```

Preview without changing anything:

```sh
SERVER=ubuntu@YOUR_SERVER_IP ./deploy/deploy.sh --dry-run
```

`deploy.sh` uploads the project (excluding `.venv`, `.env`, databases, `media/`,
`staticfiles/` and local credentials), then runs `deploy/server-update.sh` on the
server. That script runs `manage.py check --deploy`, installs requirements,
migrates, collects static files, fixes media/static ownership and restarts the
service. Finally `deploy.sh` polls `http://127.0.0.1:8001/health/` and prints the
service log if the app does not come back.

The first bootstrap still uses the manual copy in section 3 because the
virtualenv and environment file do not exist yet. `deploy.sh` refuses to run
until `deploy/oracle-setup.sh` has created them.

If you change `deploy/nginx.conf`, apply it by re-running the TLS script (it
reinstalls the site from the repository copy and reloads Nginx):

```sh
sudo DOMAIN=cloud9ke.qd.je bash /srv/cloud9/deploy/tls-setup.sh
```

Run the production checks after every deploy and after a restore:

```sh
sudo /srv/cloud9/deploy/preflight.sh
```

`preflight.sh` checks the environment file, secrets, allowed hosts, database
connection, service state, Nginx configuration, TLS certificate and expiry,
certbot timer, fail2ban, listening ports, disk space, backup age and the public
health endpoint. It exits non-zero if anything required is broken.

## Restoring a backup

To put back a database dump and/or media archive:

```sh
sudo deploy/restore.sh --db /var/backups/cloud9/db-TIMESTAMP.dump
sudo deploy/restore.sh --db /var/backups/cloud9/db-TIMESTAMP.dump \
  --media /var/backups/cloud9/media-TIMESTAMP.tar.gz
```

The script refuses unreadable or corrupt backups, takes a safety backup, stops
the service, recreates the database, restores media into place (keeping the old
`media/` directory), starts the service and health-checks it. Use `--yes` for
non-interactive runs.

To pull the newest backup back from R2 first:

```sh
sudo rclone --config /root/.config/rclone/rclone.conf copy r2:cloud9-backups /var/backups/cloud9
```

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Browser cannot resolve the domain | DigitalPlat records wrong, or DNS still propagating |
| Certificate request fails | DNS not pointing at the VM yet, or port 80 blocked |
| `400 Bad Request` | Domain missing from `DJANGO_ALLOWED_HOSTS` |
| `403 CSRF verification failed` | Domain missing from `CSRF_TRUSTED_ORIGINS` |
| `502 Bad Gateway` | Gunicorn not running on `127.0.0.1:8001` |
| Nginx will not start after setup | Certificate missing; run `deploy/tls-setup.sh` |
| Static files 404 | `collectstatic` not run, or Nginx alias path wrong |
| Uploads fail | `media/` not writable by `www-data` or file too large |
| Password-reset email missing | Brevo domain not verified, SMTP key wrong, or mail in spam |
| Everyone locked out of login | Clear with `manage.py unlock_logins --all`; check fail2ban did not ban the IP |
| Certificate expires soon | `systemctl status certbot.timer`, then `sudo certbot renew --dry-run` |

## Useful commands

```sh
sudo systemctl status cloud9
sudo journalctl -u cloud9 -n 100 --no-pager
sudo tail -f /var/log/nginx/error.log
sudo /usr/local/sbin/cloud9-backup
sudo /srv/cloud9/deploy/preflight.sh
sudo certbot certificates
sudo certbot renew --dry-run
sudo fail2ban-client status sshd
cd /srv/cloud9 && .venv/bin/python manage.py check --deploy
```

See the main `README.md` for local development, admin accounts, WhatsApp setup
and the test suite.
