#!/usr/bin/env bash
# Production sanity checks for the CLOUD9 KENYA Oracle deployment.
# Run as root on the server after setup, after every deploy, and after a
# restore:
#   sudo /srv/cloud9/deploy/preflight.sh
set -uo pipefail

APP_DIR="${APP_DIR:-/srv/cloud9}"
ENV_FILE="${ENV_FILE:-/etc/cloud9/cloud9.env}"
SERVICE="${SERVICE:-cloud9}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/cloud9}"
LE_CERT_DIR="${LE_CERT_DIR:-/etc/letsencrypt/live}"
MIN_FREE_PERCENT="${MIN_FREE_PERCENT:-15}"
BACKUP_MAX_HOURS="${BACKUP_MAX_HOURS:-36}"

FAILED=0
WARNED=0

pass() { printf 'PASS  %s\n' "$*"; }
warn() { printf 'WARN  %s\n' "$*"; WARNED=$((WARNED + 1)); }
fail() { printf 'FAIL  %s\n' "$*"; FAILED=$((FAILED + 1)); }
section() { printf '\n== %s ==\n' "$*"; }

section "Files and permissions"
if [ -f "$APP_DIR/manage.py" ]; then
    pass "project found at $APP_DIR"
else
    fail "missing $APP_DIR/manage.py"
fi

if [ -f "$ENV_FILE" ]; then
    pass "environment file exists"
    mode="$(stat -c '%a' "$ENV_FILE" 2>/dev/null || echo unknown)"
    case "$mode" in
        600|640|400|440) pass "environment mode $mode" ;;
        *) warn "environment mode is $mode; use 600" ;;
    esac
    owner="$(stat -c '%U' "$ENV_FILE" 2>/dev/null || echo unknown)"
    if [ "$owner" = "root" ]; then
        pass "environment file owned by root"
    else
        warn "environment file owned by $owner, not root"
    fi
else
    fail "missing environment file $ENV_FILE"
fi

if [ -x "$APP_DIR/.venv/bin/python" ]; then
    pass "virtualenv found"
else
    fail "missing $APP_DIR/.venv/bin/python"
fi

section "Environment"
if [ -f "$ENV_FILE" ]; then
    set -a
    # shellcheck disable=SC1090
    if . "$ENV_FILE"; then
        pass "environment file loaded"
    else
        fail "environment file could not be loaded"
    fi
    set +a
fi

check_value() {
    local name="$1"
    local value="${!name:-}"
    if [ -z "$value" ]; then
        fail "$name is empty"
    elif [[ "$value" == replace-* ]]; then
        fail "$name still contains the placeholder"
    else
        pass "$name is set"
    fi
}

check_value DJANGO_SECRET_KEY
check_value POSTGRES_DB
check_value POSTGRES_USER
check_value POSTGRES_PASSWORD
check_value GREENAPI_ID_INSTANCE
check_value GREENAPI_API_TOKEN
check_value WHATSAPP_ALERT_TO
check_value EMAIL_HOST
check_value EMAIL_HOST_USER
check_value EMAIL_HOST_PASSWORD
check_value DEFAULT_FROM_EMAIL

if [ -n "${DJANGO_SECRET_KEY:-}" ] && [ "${#DJANGO_SECRET_KEY}" -ge 50 ]; then
    pass "DJANGO_SECRET_KEY length is adequate"
else
    fail "DJANGO_SECRET_KEY is shorter than 50 characters"
fi
if [ "${DJANGO_DEBUG:-}" = "0" ]; then
    pass "DJANGO_DEBUG=0"
else
    fail "DJANGO_DEBUG must be 0 in production"
fi
if [ "${DJANGO_SECURE:-}" = "1" ]; then
    pass "DJANGO_SECURE=1"
else
    fail "DJANGO_SECURE must be 1 in production"
fi

SITE_URL="${SITE_URL:-}"
SITE_HOST="${SITE_HOST:-$(printf '%s' "$SITE_URL" | sed -E 's#^https?://([^/]+).*#\1#')}"
SITE_HOST="${SITE_HOST:-cloud9ke.qd.je}"
CERT_FILE="${CERT_FILE:-$LE_CERT_DIR/$SITE_HOST/fullchain.pem}"
KEY_FILE="${KEY_FILE:-$LE_CERT_DIR/$SITE_HOST/privkey.pem}"

case ",${DJANGO_ALLOWED_HOSTS:-}," in
    *",$SITE_HOST,"*) pass "DJANGO_ALLOWED_HOSTS includes $SITE_HOST" ;;
    *) fail "DJANGO_ALLOWED_HOSTS does not include $SITE_HOST" ;;
esac
case ",${CSRF_TRUSTED_ORIGINS:-}," in
    *",$SITE_URL,"*) pass "CSRF_TRUSTED_ORIGINS includes $SITE_URL" ;;
    *) fail "CSRF_TRUSTED_ORIGINS does not include $SITE_URL" ;;
esac
case "$SITE_URL" in
    https://*) pass "SITE_URL uses HTTPS" ;;
    *) fail "SITE_URL should start with https://" ;;
esac

if [ -n "${RCLONE_REMOTE:-}" ]; then
    pass "RCLONE_REMOTE is configured"
else
    warn "RCLONE_REMOTE is empty; backups are local only"
fi
if [ -n "${HEALTHCHECK_URL:-}" ]; then
    pass "HEALTHCHECK_URL is configured"
else
    warn "HEALTHCHECK_URL is empty; missed backups will not alert"
fi

section "Django"
if [ -d "$APP_DIR" ] && cd "$APP_DIR"; then
    if .venv/bin/python manage.py check >/tmp/cloud9-preflight-check.log 2>&1; then
        pass "manage.py check"
    else
        fail "manage.py check"
        sed 's/^/      /' /tmp/cloud9-preflight-check.log
    fi

    if deploy_output="$(.venv/bin/python manage.py check --deploy 2>&1)"; then
        unexpected="$(printf '%s\n' "$deploy_output" \
            | grep -E '^\?: \(security\.' \
            | grep -vE 'security\.W005|security\.W021' || true)"
        if [ -n "$unexpected" ]; then
            fail "check --deploy has unexpected warnings"
            printf '%s\n' "$unexpected" | sed 's/^/      /'
        elif printf '%s\n' "$deploy_output" | grep -q 'WARNINGS:'; then
            warn "check --deploy has only the intentional HSTS warnings"
        else
            pass "check --deploy is clean"
        fi
    else
        fail "manage.py check --deploy"
        printf '%s\n' "$deploy_output" | sed 's/^/      /'
    fi

    if .venv/bin/python manage.py shell -c \
        "from django.db import connection; connection.ensure_connection(); print('db ok')" \
        >/tmp/cloud9-preflight-db.log 2>&1; then
        pass "database connection"
    else
        fail "database connection"
        sed 's/^/      /' /tmp/cloud9-preflight-db.log
    fi
else
    fail "could not enter $APP_DIR"
fi

section "Services and proxy"
if command -v systemctl >/dev/null 2>&1; then
    if systemctl is-active --quiet "$SERVICE"; then
        pass "$SERVICE is active"
    else
        fail "$SERVICE is not active"
    fi
else
    warn "systemctl is not available"
fi

if command -v nginx >/dev/null 2>&1; then
    if nginx -t >/tmp/cloud9-preflight-nginx.log 2>&1; then
        pass "nginx configuration test"
    else
        fail "nginx configuration test"
        sed 's/^/      /' /tmp/cloud9-preflight-nginx.log
    fi
else
    fail "nginx is not installed"
fi

if [ -f "$CERT_FILE" ]; then
    pass "TLS certificate exists"
    if command -v openssl >/dev/null 2>&1 && \
       ! openssl x509 -checkend 2592000 -noout -in "$CERT_FILE" >/dev/null 2>&1; then
        warn "TLS certificate expires within 30 days"
    fi
else
    fail "missing TLS certificate $CERT_FILE"
fi

if [ -f "$KEY_FILE" ]; then
    pass "TLS private key exists"
    mode="$(stat -c '%a' "$KEY_FILE" 2>/dev/null || echo unknown)"
    case "$mode" in
        600|400) pass "private key mode $mode" ;;
        *) warn "private key mode is $mode; use 600" ;;
    esac
else
    fail "missing TLS private key $KEY_FILE"
fi

if command -v certbot >/dev/null 2>&1; then
    if systemctl is-active --quiet certbot.timer 2>/dev/null; then
        pass "certbot renewal timer is active"
    else
        warn "certbot.timer is not active; the certificate will not renew"
    fi
else
    fail "certbot is not installed; the certificate will expire"
fi

if command -v fail2ban-client >/dev/null 2>&1; then
    if fail2ban-client status sshd >/dev/null 2>&1; then
        pass "fail2ban sshd jail is active"
    else
        warn "fail2ban is installed but the sshd jail is not active"
    fi
else
    warn "fail2ban is not installed"
fi

if command -v ss >/dev/null 2>&1; then
    if ss -ltn 2>/dev/null | grep -q '127.0.0.1:8001'; then
        pass "Gunicorn is listening on 127.0.0.1:8001"
    else
        fail "nothing is listening on 127.0.0.1:8001"
    fi
    if ss -ltn 2>/dev/null | grep -qE '(:443|:80)[[:space:]]'; then
        pass "Nginx is listening on 80/443"
    else
        warn "Nginx does not appear to be listening on 80/443"
    fi
else
    warn "ss is not available; skipped port checks"
fi

section "Capacity and backups"
if [ -d "$APP_DIR" ]; then
    use="$(df -P "$APP_DIR" | awk 'NR==2 {gsub(/%/, "", $5); print $5}')"
    if [ -n "$use" ] && [ "$use" -ge $((100 - MIN_FREE_PERCENT)) ]; then
        fail "disk is ${use}% used; keep at least ${MIN_FREE_PERCENT}% free"
    elif [ -n "$use" ] && [ "$use" -ge 80 ]; then
        warn "disk is ${use}% used"
    else
        pass "disk usage is ${use:-unknown}%"
    fi
fi

newest="$(find "$BACKUP_DIR" -maxdepth 1 -type f -name 'db-*' \
    -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -n 1)"
if [ -n "$newest" ]; then
    newest_epoch="${newest%%.*}"
    age_hours=$(( ($(date +%s) - newest_epoch) / 3600 ))
    if [ "$age_hours" -le "$BACKUP_MAX_HOURS" ]; then
        pass "newest database backup is ${age_hours}h old"
    else
        warn "newest database backup is ${age_hours}h old"
    fi
else
    warn "no database backup found in $BACKUP_DIR"
fi

section "Public health"
if [ -n "$SITE_URL" ]; then
    health_body="/tmp/cloud9-preflight-health.json"
    if curl -fsS --max-time 10 "${SITE_URL%/}/health/" -o "$health_body" 2>/dev/null \
        && grep -q '"status": *"ok"' "$health_body"; then
        pass "public health endpoint returns status ok"
    else
        warn "public health check failed (DNS, TLS or the VM?)"
    fi
    rm -f "$health_body"
else
    warn "SITE_URL is empty; skipped public health check"
fi

printf '\n%d failure(s), %d warning(s).\n' "$FAILED" "$WARNED"
[ "$FAILED" -eq 0 ]
