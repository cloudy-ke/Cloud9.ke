#!/usr/bin/env bash
# Back up the CLOUD9 KENYA database and uploaded media.
# Install as /usr/local/sbin/cloud9-backup and run daily from cron.
#
# Local backups go to /var/backups/cloud9. When RCLONE_REMOTE is set (for
# example r2:cloud9-backups), the same files are copied to Cloudflare R2 /
# Backblaze B2 and old remote copies are pruned.
set -euo pipefail
umask 077

APP_DIR="${APP_DIR:-/srv/cloud9}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/cloud9}"
KEEP_DAYS="${KEEP_DAYS:-14}"
ENV_FILE="${ENV_FILE:-/etc/cloud9/cloud9.env}"
STAMP="$(date +%Y%m%d-%H%M%S)"
DB_FILE=""
MEDIA_FILE=""

if [ -f "$ENV_FILE" ]; then
    set -a
    # shellcheck disable=SC1090
    . "$ENV_FILE"
    set +a
fi

install -d -m 700 "$BACKUP_DIR"

if [ -n "${POSTGRES_DB:-}" ]; then
    DB_FILE="$BACKUP_DIR/db-$STAMP.dump"
    PGPASSWORD="${POSTGRES_PASSWORD:-}" pg_dump \
        --host="${POSTGRES_HOST:-127.0.0.1}" \
        --port="${POSTGRES_PORT:-5432}" \
        --username="${POSTGRES_USER:-cloud9}" \
        --format=custom \
        --file="$DB_FILE" \
        "$POSTGRES_DB"
else
    DB_FILE="$BACKUP_DIR/db-$STAMP.sqlite3"
    if [ ! -f "$APP_DIR/db.sqlite3" ]; then
        echo "SQLite database not found: $APP_DIR/db.sqlite3" >&2
        exit 1
    fi
    sqlite3 "$APP_DIR/db.sqlite3" ".backup '$DB_FILE'"
fi

if [ ! -s "$DB_FILE" ]; then
    echo "Database backup is empty: $DB_FILE" >&2
    exit 1
fi

if [ -d "$APP_DIR/media" ]; then
    MEDIA_FILE="$BACKUP_DIR/media-$STAMP.tar.gz"
    tar -czf "$MEDIA_FILE" -C "$APP_DIR" media
fi

# Copy this run's files off the server. A configured remote that fails must
# fail the job, otherwise monitoring would report a successful backup.
if [ -n "${RCLONE_REMOTE:-}" ]; then
    if ! command -v rclone >/dev/null 2>&1; then
        echo "RCLONE_REMOTE is set but rclone is not installed." >&2
        exit 1
    fi
    RCLONE_CONFIG="${RCLONE_CONFIG:-/root/.config/rclone/rclone.conf}"
    rclone --config "$RCLONE_CONFIG" copyto \
        "$DB_FILE" "$RCLONE_REMOTE/$(basename "$DB_FILE")"
    if [ -n "$MEDIA_FILE" ]; then
        rclone --config "$RCLONE_CONFIG" copyto \
            "$MEDIA_FILE" "$RCLONE_REMOTE/$(basename "$MEDIA_FILE")"
    fi
    rclone --config "$RCLONE_CONFIG" delete "$RCLONE_REMOTE" \
        --min-age "${KEEP_DAYS}d" \
        --include 'db-*' --include 'media-*'
    rclone --config "$RCLONE_CONFIG" rmdirs "$RCLONE_REMOTE" --leave-root
else
    echo "RCLONE_REMOTE is empty; this backup is local only." >&2
fi

find "$BACKUP_DIR" -type f -mtime +"$KEEP_DAYS" -delete

# Optional dead-man's-switch ping (healthchecks.io). A failed run exits before
# this point, so the monitor alerts when the ping stops arriving.
if [ -n "${HEALTHCHECK_URL:-}" ]; then
    curl -fsS -m 10 "$HEALTHCHECK_URL" >/dev/null || true
fi

printf 'Backup complete: %s\n' "$STAMP"
