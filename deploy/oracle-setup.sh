#!/usr/bin/env bash
# One-time bootstrap for CLOUD9 KENYA on Ubuntu (Oracle Cloud Always Free).
#
# Run after the project has been copied to /srv/cloud9:
#   sudo bash /srv/cloud9/deploy/oracle-setup.sh
#
# This installs system packages, creates PostgreSQL, writes a starter
# /etc/cloud9/cloud9.env with generated secrets, and prepares the virtualenv.
# It does not install the Nginx site or start the app; the README covers those
# steps and the first migrate/collectstatic/createsuperuser run.
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
    echo "Run this script with sudo." >&2
    exit 1
fi

APP_DIR="${APP_DIR:-/srv/cloud9}"
ENV_DIR="${ENV_DIR:-/etc/cloud9}"
ENV_FILE="$ENV_DIR/cloud9.env"
WEB_USER="${WEB_USER:-www-data}"
DB_NAME="${POSTGRES_DB:-}"
DB_USER="${POSTGRES_USER:-}"

# Read a simple KEY=value line from the environment file, stripping optional
# matching quotes, so quoted values still work here.
read_env() {
    sed -n "s/^$1=//p" "$ENV_FILE" | head -n 1 \
        | sed -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'$/\1/"
}

# Reuse the database name and role from an existing environment file so a
# re-run does not create a second database.
if [ -f "$ENV_FILE" ]; then
    if [ -z "$DB_NAME" ]; then
        DB_NAME="$(read_env POSTGRES_DB)"
    fi
    if [ -z "$DB_USER" ]; then
        DB_USER="$(read_env POSTGRES_USER)"
    fi
fi
DB_NAME="${DB_NAME:-cloud9}"
DB_USER="${DB_USER:-cloud9}"

if [ ! -f "$APP_DIR/manage.py" ]; then
    echo "Copy the project to $APP_DIR first; $APP_DIR/manage.py is missing." >&2
    exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y \
    python3-venv python3-pip \
    nginx \
    postgresql postgresql-contrib \
    sqlite3 curl rclone \
    certbot fail2ban unattended-upgrades

install -d -m 755 "$APP_DIR" "$APP_DIR/media" "$APP_DIR/staticfiles"
install -d -m 700 "$ENV_DIR" /var/backups/cloud9
install -d -m 755 /var/www/certbot

# Keep the SSH-only jail on by default. Nginx auth posts return 200, so
# application login throttling stays in Django rather than fail2ban.
if [ ! -f /etc/fail2ban/jail.local ]; then
    cat >/etc/fail2ban/jail.local <<'EOF'
[DEFAULT]
bantime = 1h
findtime = 10m
maxretry = 5
backend = systemd

[sshd]
enabled = true
EOF
fi
systemctl enable --now fail2ban

# Security updates without a manual apt run.
cat >/etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF

# Reuse secrets from an existing env file so re-running the script does not
# lock Django out of PostgreSQL or rotate the signing key.
DB_PASS=""
SECRET=""
if [ -f "$ENV_FILE" ]; then
    DB_PASS="$(read_env POSTGRES_PASSWORD)"
    SECRET="$(read_env DJANGO_SECRET_KEY)"
fi

NEED_DB_PASS=0
if [ -z "$DB_PASS" ] || [ "$DB_PASS" = "replace-with-a-database-password" ]; then
    DB_PASS="${CLOUD9_DB_PASSWORD:-$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')}"
    NEED_DB_PASS=1
fi

NEED_SECRET=0
if [ -z "$SECRET" ] || [ "$SECRET" = "replace-with-a-long-random-secret" ]; then
    SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')"
    NEED_SECRET=1
fi

sudo -u postgres psql -v ON_ERROR_STOP=1 -v dbuser="$DB_USER" -v pw="$DB_PASS" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'dbuser', :'pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'dbuser')\gexec
SELECT format('ALTER ROLE %I WITH LOGIN PASSWORD %L', :'dbuser', :'pw')\gexec
SQL

sudo -u postgres psql -v ON_ERROR_STOP=1 -v dbname="$DB_NAME" -v dbuser="$DB_USER" <<'SQL'
SELECT format('CREATE DATABASE %I OWNER %I', :'dbname', :'dbuser')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'dbname')\gexec
SQL

if [ ! -f "$ENV_FILE" ]; then
    cp "$APP_DIR/.env.example" "$ENV_FILE"
    echo "Created a starter environment file: $ENV_FILE"
else
    echo "Kept the existing environment file: $ENV_FILE"
fi
if [ "$NEED_SECRET" = "1" ]; then
    sed -i "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=$SECRET|" "$ENV_FILE"
fi
if [ "$NEED_DB_PASS" = "1" ]; then
    sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$DB_PASS|" "$ENV_FILE"
fi
sed -i "s|^POSTGRES_DB=.*|POSTGRES_DB=$DB_NAME|" "$ENV_FILE"
sed -i "s|^POSTGRES_USER=.*|POSTGRES_USER=$DB_USER|" "$ENV_FILE"
chmod 600 "$ENV_FILE"

if [ ! -x "$APP_DIR/.venv/bin/python" ]; then
    python3 -m venv "$APP_DIR/.venv"
fi
"$APP_DIR/.venv/bin/pip" install --upgrade pip wheel
"$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt"

chown -R "$WEB_USER:$WEB_USER" "$APP_DIR/media" "$APP_DIR/staticfiles"

cat <<EOF

Bootstrap complete.

Edit the environment file before going live:
  sudo nano $ENV_FILE
Set DJANGO_ALLOWED_HOSTS, CSRF_TRUSTED_ORIGINS, SITE_URL, the Green API
credentials and the Brevo SMTP details.

Then run migrations, collectstatic, create the admin user, install the
systemd unit, run deploy/tls-setup.sh and install the Nginx site. The exact
commands are in deploy/ORACLE_DEPLOY.md.
EOF
