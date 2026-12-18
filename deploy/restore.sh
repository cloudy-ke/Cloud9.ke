#!/usr/bin/env bash
# Restore the CLOUD9 KENYA database and (optionally) media from a backup made by
# deploy/backup.sh. Run as root on the server.
#
# Usage:
#   sudo deploy/restore.sh --db /var/backups/cloud9/db-20261208-021500.dump
#   sudo deploy/restore.sh --db ... --media /var/backups/cloud9/media-....tar.gz
#   sudo deploy/restore.sh --db ... --yes
#
# The live database is replaced. A safety backup is taken first when the
# installed cloud9-backup command exists. The previous media directory is kept
# next to the backups.
set -euo pipefail

APP_DIR="${APP_DIR:-/srv/cloud9}"
ENV_FILE="${ENV_FILE:-/etc/cloud9/cloud9.env}"
SERVICE="${SERVICE:-cloud9}"
WEB_USER="${WEB_USER:-www-data}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/cloud9}"
DB_FILE=""
MEDIA_FILE=""
ASSUME_YES=0

usage() {
    cat <<'EOF'
Usage: sudo deploy/restore.sh --db FILE [--media FILE] [--yes]

  --db FILE      PostgreSQL custom dump or SQLite database file
  --media FILE   media tar.gz produced by deploy/backup.sh
  --yes          skip the interactive confirmation
EOF
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --db) DB_FILE="${2:-}"; shift 2 ;;
        --media) MEDIA_FILE="${2:-}"; shift 2 ;;
        --yes|-y) ASSUME_YES=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage; exit 2 ;;
    esac
done

if [ "$(id -u)" -ne 0 ]; then
    echo "Run this script with sudo." >&2
    exit 1
fi
if [ -z "$DB_FILE" ]; then
    usage
    exit 2
fi
if [ ! -s "$DB_FILE" ]; then
    echo "Database backup is missing or empty: $DB_FILE" >&2
    exit 1
fi
if [ -n "$MEDIA_FILE" ] && [ ! -s "$MEDIA_FILE" ]; then
    echo "Media backup is missing or empty: $MEDIA_FILE" >&2
    exit 1
fi
if [ ! -f "$ENV_FILE" ]; then
    echo "Missing environment file: $ENV_FILE" >&2
    exit 1
fi

set -a
# shellcheck disable=SC1090
. "$ENV_FILE"
set +a

STAMP="$(date +%Y%m%d-%H%M%S)"
SITE_HOST="${SITE_HOST:-$(printf '%s' "${SITE_URL:-}" | sed -E 's#^https?://([^/]+).*#\1#')}"
SITE_HOST="${SITE_HOST:-cloud9ke.qd.je}"

# Validate the dump before taking the shop down.
if [ -n "${POSTGRES_DB:-}" ]; then
    if ! command -v pg_restore >/dev/null 2>&1; then
        echo "pg_restore is not installed." >&2
        exit 1
    fi
    if ! pg_restore --list "$DB_FILE" >/dev/null 2>&1; then
        echo "Not a valid PostgreSQL custom-format dump: $DB_FILE" >&2
        exit 1
    fi
else
    if ! command -v sqlite3 >/dev/null 2>&1; then
        echo "sqlite3 is not installed." >&2
        exit 1
    fi
    if [ "$(sqlite3 "$DB_FILE" 'PRAGMA integrity_check;')" != "ok" ]; then
        echo "SQLite integrity check failed: $DB_FILE" >&2
        exit 1
    fi
fi

if [ -n "$MEDIA_FILE" ]; then
    if ! tar -tzf "$MEDIA_FILE" >/dev/null 2>&1; then
        echo "Media archive is not a readable tar.gz: $MEDIA_FILE" >&2
        exit 1
    fi
fi

if [ "$ASSUME_YES" != "1" ]; then
    if [ ! -t 0 ]; then
        echo "Non-interactive session; rerun with --yes." >&2
        exit 1
    fi
    echo "This will replace the live database${MEDIA_FILE:+ and media} for ${SITE_URL:-the shop}."
    read -r -p "Type RESTORE to continue: " reply
    if [ "$reply" != "RESTORE" ]; then
        echo "Aborted."
        exit 1
    fi
fi

install -d -m 700 "$BACKUP_DIR"
echo "Taking a safety backup of the current state..."
if [ -x /usr/local/sbin/cloud9-backup ]; then
    /usr/local/sbin/cloud9-backup || echo "Warning: the safety backup failed; continuing." >&2
else
    echo "Warning: /usr/local/sbin/cloud9-backup is not installed." >&2
fi

echo "Stopping $SERVICE..."
systemctl stop "$SERVICE" || true

if [ -n "${POSTGRES_DB:-}" ]; then
    echo "Recreating PostgreSQL database ${POSTGRES_DB}..."
    sudo -u postgres psql -d postgres -v ON_ERROR_STOP=1 -v dbname="$POSTGRES_DB" <<'SQL'
SELECT pg_terminate_backend(pid)
FROM pg_stat_activity
WHERE datname = :'dbname' AND pid <> pg_backend_pid();
SQL
    sudo -u postgres dropdb --if-exists "$POSTGRES_DB"
    sudo -u postgres createdb --owner="${POSTGRES_USER:-cloud9}" "$POSTGRES_DB"
    # Connect as the application role so the restored tables are owned by the
    # same role the app uses. The dump is fed on stdin because the backup
    # directory is root-only and postgres cannot read it directly.
    PGPASSWORD="${POSTGRES_PASSWORD:-}" pg_restore \
        --host="${POSTGRES_HOST:-127.0.0.1}" \
        --port="${POSTGRES_PORT:-5432}" \
        --username="${POSTGRES_USER:-cloud9}" \
        --no-owner --no-privileges \
        --dbname="$POSTGRES_DB" < "$DB_FILE"
else
    echo "Restoring SQLite database..."
    if [ -f "$APP_DIR/db.sqlite3" ]; then
        mv "$APP_DIR/db.sqlite3" "$BACKUP_DIR/db-pre-restore-$STAMP.sqlite3"
    fi
    install -m 640 "$DB_FILE" "$APP_DIR/db.sqlite3"
    chown "$WEB_USER:$WEB_USER" "$APP_DIR/db.sqlite3"
fi

if [ -n "$MEDIA_FILE" ]; then
    echo "Restoring media..."
    TMP_MEDIA="$(mktemp -d)"
    trap 'rm -rf "$TMP_MEDIA"' EXIT
    tar -xzf "$MEDIA_FILE" -C "$TMP_MEDIA"
    if [ ! -d "$TMP_MEDIA/media" ]; then
        echo "Media archive does not contain a media/ directory." >&2
        exit 1
    fi
    if [ -d "$APP_DIR/media" ]; then
        mv "$APP_DIR/media" "$BACKUP_DIR/media-pre-restore-$STAMP"
    fi
    mv "$TMP_MEDIA/media" "$APP_DIR/media"
    chown -R "$WEB_USER:$WEB_USER" "$APP_DIR/media"
fi

echo "Starting $SERVICE..."
systemctl start "$SERVICE"

for attempt in 1 2 3 4 5 6 7 8 9 10; do
    health_body="/tmp/cloud9-restore-health.$$"
    if curl -fsS --max-time 5 -H "Host: $SITE_HOST" \
        -H "X-Forwarded-Proto: https" \
        http://127.0.0.1:8001/health/ -o "$health_body" \
        && grep -q '"status": *"ok"' "$health_body"; then
        rm -f "$health_body"
        echo "Restore complete: $SITE_HOST is healthy."
        if [ -n "$MEDIA_FILE" ]; then
            echo "Previous media kept at: $BACKUP_DIR/media-pre-restore-$STAMP"
        fi
        exit 0
    fi
    rm -f "$health_body"
    sleep 2
done

echo "Restore finished, but the health check failed." >&2
journalctl -u "$SERVICE" -n 40 --no-pager || true
exit 1
