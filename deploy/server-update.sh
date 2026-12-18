#!/usr/bin/env bash
# Apply an already-uploaded release on the CLOUD9 KENYA server.
# Normally called by deploy/deploy.sh, but it can be run directly as root:
#   sudo APP_DIR=/srv/cloud9 bash deploy/server-update.sh
set -euo pipefail

APP_DIR="${APP_DIR:-/srv/cloud9}"
ENV_FILE="${ENV_FILE:-/etc/cloud9/cloud9.env}"
WEB_USER="${WEB_USER:-www-data}"
SERVICE="${SERVICE:-cloud9}"

if [ ! -f "$APP_DIR/manage.py" ]; then
    echo "Missing $APP_DIR/manage.py; upload a release first." >&2
    exit 1
fi
if [ ! -f "$ENV_FILE" ]; then
    echo "Missing environment file: $ENV_FILE" >&2
    exit 1
fi
if [ ! -x "$APP_DIR/.venv/bin/python" ]; then
    echo "Missing $APP_DIR/.venv; run deploy/oracle-setup.sh first." >&2
    exit 1
fi

cd "$APP_DIR"
set -a
# shellcheck disable=SC1090
. "$ENV_FILE"
set +a

# Fail before touching the database if the production settings are invalid.
.venv/bin/python manage.py check --deploy

.venv/bin/pip install --upgrade pip wheel >/dev/null
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate --noinput
.venv/bin/python manage.py collectstatic --noinput

install -d -m 755 "$APP_DIR/media" "$APP_DIR/staticfiles"
chown -R "$WEB_USER:$WEB_USER" "$APP_DIR/staticfiles" "$APP_DIR/media"
systemctl restart "$SERVICE"

printf 'Release applied and %s restarted.\n' "$SERVICE"
