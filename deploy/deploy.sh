#!/usr/bin/env bash
# Upload the project from this machine and apply it on the CLOUD9 KENYA server.
#
# Usage:
#   SERVER=ubuntu@203.0.113.10 SSH_KEY=~/.ssh/cloud9 ./deploy/deploy.sh
#   SERVER=ubuntu@203.0.113.10 ./deploy/deploy.sh --dry-run
#
# The remote server must already have been bootstrapped with
# deploy/oracle-setup.sh and have the systemd and Nginx units installed.
set -euo pipefail

SERVER="${SERVER:-}"
SSH_KEY="${SSH_KEY:-}"
APP_DIR="${APP_DIR:-/srv/cloud9}"
ENV_FILE="${ENV_FILE:-/etc/cloud9/cloud9.env}"
SERVICE="${SERVICE:-cloud9}"
WEB_USER="${WEB_USER:-www-data}"
SITE_HOST="${SITE_HOST:-cloud9ke.qd.je}"
DRY_RUN=0

usage() {
    cat <<'EOF'
Usage: SERVER=user@host [SSH_KEY=path] ./deploy/deploy.sh [--dry-run]

Environment overrides:
  APP_DIR     remote project directory (default /srv/cloud9)
  ENV_FILE    remote environment file (default /etc/cloud9/cloud9.env)
  SERVICE     systemd service name (default cloud9)
  WEB_USER    user that owns media/static (default www-data)
  SITE_HOST   Host header used for the local health check (default cloud9ke.qd.je)
EOF
}

case "${1:-}" in
    --dry-run) DRY_RUN=1 ;;
    -h|--help) usage; exit 0 ;;
    '') ;;
    *) echo "Unknown option: $1" >&2; usage; exit 2 ;;
esac

if [ -z "$SERVER" ]; then
    echo "Set SERVER=user@host (for example SERVER=ubuntu@203.0.113.10)." >&2
    usage
    exit 2
fi

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SSH_OPTS=(-o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new)
if [ -n "$SSH_KEY" ]; then
    SSH_OPTS+=(-i "$SSH_KEY")
fi

TAR_EXCLUDES=(
    --exclude='.venv'
    --exclude='db.sqlite3'
    --exclude='*.sqlite3'
    --exclude='media'
    --exclude='staticfiles'
    --exclude='.env'
    --exclude='.local-credentials.txt'
    --exclude='__pycache__'
    --exclude='*.pyc'
    --exclude='.git'
    --exclude='.DS_Store'
    --exclude='*.log'
)

# Note: extraction overwrites files but does not delete files that were removed
# locally. Remove stale modules on the server if you rename or delete files.

if [ "$DRY_RUN" = "1" ]; then
    echo "Project: $PROJECT_DIR"
    echo "Target:  $SERVER:$APP_DIR"
    echo "Would upload the project, excluding .venv, .env, db, media and staticfiles."
    echo "Would run: sudo env APP_DIR=$APP_DIR ENV_FILE=$ENV_FILE SERVICE=$SERVICE bash $APP_DIR/deploy/server-update.sh"
    echo "Would health-check http://127.0.0.1:8001/health/ with Host: $SITE_HOST"
    exit 0
fi

echo "Checking SSH to $SERVER..."
ssh "${SSH_OPTS[@]}" "$SERVER" 'true'

echo "Uploading release..."
tar -czf - "${TAR_EXCLUDES[@]}" -C "$PROJECT_DIR" . \
    | ssh "${SSH_OPTS[@]}" "$SERVER" 'cat > /tmp/cloud9-release.tgz'

echo "Unpacking and applying..."
ssh "${SSH_OPTS[@]}" "$SERVER" \
    "sudo install -d -m 755 '$APP_DIR' && \
     sudo tar -xzf /tmp/cloud9-release.tgz -C '$APP_DIR' && \
     rm -f /tmp/cloud9-release.tgz && \
     sudo env APP_DIR='$APP_DIR' ENV_FILE='$ENV_FILE' WEB_USER='$WEB_USER' SERVICE='$SERVICE' \
       bash '$APP_DIR/deploy/server-update.sh'"

echo "Waiting for health..."
if ssh "${SSH_OPTS[@]}" "$SERVER" "SITE_HOST='$SITE_HOST' bash -s" <<'REMOTE'
for attempt in 1 2 3 4 5 6 7 8 9 10; do
    if curl -fsS --max-time 5 -H "Host: $SITE_HOST" \
        -H "X-Forwarded-Proto: https" \
        http://127.0.0.1:8001/health/ \
        | grep -q '"status": *"ok"'; then
        exit 0
    fi
    sleep 2
done
exit 1
REMOTE
then
    echo "Deploy complete: $SITE_HOST is healthy."
else
    echo "Deploy applied, but the health check failed." >&2
    ssh "${SSH_OPTS[@]}" "$SERVER" \
        "sudo journalctl -u '$SERVICE' -n 40 --no-pager" || true
    exit 1
fi
