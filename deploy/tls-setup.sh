#!/usr/bin/env bash
# Obtain the Let's Encrypt certificate for CLOUD9 KENYA, then install the
# production Nginx site that uses it.
#
# Run on the server once, after the DNS A records point at this VM:
#   sudo DOMAIN=cloud9ke.qd.je LETSENCRYPT_EMAIL=you@example.com \
#       bash /srv/cloud9/deploy/tls-setup.sh
#
# Safe to re-run. A valid existing certificate is kept and the script only
# refreshes Nginx, so it can also be used after changing the Nginx config.
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
    echo "Run this script with sudo." >&2
    exit 1
fi

DOMAIN="${DOMAIN:-cloud9ke.qd.je}"
ALT_NAMES="${ALT_NAMES:-www.$DOMAIN}"
EMAIL="${LETSENCRYPT_EMAIL:-}"
WEBROOT="${WEBROOT:-/var/www/certbot}"
NGINX_SITE="${NGINX_SITE:-/etc/nginx/sites-available/cloud9}"
APP_DIR="${APP_DIR:-/srv/cloud9}"
ACME_SITE="/etc/nginx/sites-available/cloud9-acme"
CERT_DIR="/etc/letsencrypt/live/$DOMAIN"

if ! command -v nginx >/dev/null 2>&1; then
    echo "Nginx is not installed. Run deploy/oracle-setup.sh first." >&2
    exit 1
fi
if ! command -v certbot >/dev/null 2>&1; then
    echo "certbot is not installed. Run deploy/oracle-setup.sh first." >&2
    exit 1
fi

case "$DOMAIN" in
    ''|*[!a-z0-9.-]*)
        echo "DOMAIN must be a lowercase hostname such as cloud9ke.qd.je." >&2
        exit 1
        ;;
esac

install -d -m 755 "$WEBROOT"

certificate_valid() {
    [ -f "$CERT_DIR/fullchain.pem" ] || return 1
    openssl x509 -checkend 604800 -noout -in "$CERT_DIR/fullchain.pem" >/dev/null 2>&1
}

restore_site() {
    rm -f /etc/nginx/sites-enabled/cloud9-acme "$ACME_SITE"
    if [ -f "$NGINX_SITE" ] && certificate_valid; then
        ln -sf "$NGINX_SITE" /etc/nginx/sites-enabled/cloud9
    else
        rm -f /etc/nginx/sites-enabled/cloud9
    fi
}
trap restore_site EXIT

if certificate_valid; then
    echo "Certificate for $DOMAIN is present and valid; skipping issuance."
else
    # Temporary HTTP-only site, used for the first HTTP-01 challenge.
    cat >"$ACME_SITE" <<EOF
# Temporary Certbot site, written by deploy/tls-setup.sh. Safe to delete.
server {
    listen 80;
    listen [::]:80;
    server_name $DOMAIN $ALT_NAMES;

    location ^~ /.well-known/acme-challenge/ {
        root $WEBROOT;
        default_type text/plain;
        access_log off;
    }

    location / {
        return 503;
    }
}
EOF
    ln -sf "$ACME_SITE" /etc/nginx/sites-enabled/cloud9-acme
    # The production site cannot load until the certificate exists.
    rm -f /etc/nginx/sites-enabled/cloud9

    if ! nginx -t; then
        echo "Nginx rejected the temporary ACME configuration." >&2
        exit 1
    fi
    systemctl reload nginx 2>/dev/null || systemctl start nginx

    echo "Requesting a certificate for $DOMAIN and $ALT_NAMES..."
    read -r -a names <<<"$DOMAIN $ALT_NAMES"
    args=(certonly --webroot -w "$WEBROOT" --non-interactive --agree-tos
          --no-eff-email --keep-until-expiring)
    if [ -n "$EMAIL" ]; then
        args+=(--email "$EMAIL")
    else
        echo "WARN  LETSENCRYPT_EMAIL is empty; using --register-unsafely-without-email."
        echo "      Expiry warnings will not be emailed to you."
        args+=(--register-unsafely-without-email)
    fi
    for name in "${names[@]}"; do
        args+=(-d "$name")
    done
    certbot "${args[@]}"
fi

# Reload Nginx after every successful renewal, whenever certbot runs.
install -d -m 755 /etc/letsencrypt/renewal-hooks/deploy
cat >/etc/letsencrypt/renewal-hooks/deploy/cloud9-reload-nginx <<'EOF'
#!/bin/sh
systemctl reload nginx
EOF
chmod 755 /etc/letsencrypt/renewal-hooks/deploy/cloud9-reload-nginx

# Install (or refresh) the production site now that the certificate exists.
# The repository copy is the source of truth: __DOMAIN__ is replaced here, so
# switching domain is a one-variable change and re-running this script also
# applies edits made to deploy/nginx.conf.
if [ -f "$APP_DIR/deploy/nginx.conf" ]; then
    sed "s/__DOMAIN__/$DOMAIN/g" "$APP_DIR/deploy/nginx.conf" >"$NGINX_SITE.new"
    install -m 644 "$NGINX_SITE.new" "$NGINX_SITE"
    rm -f "$NGINX_SITE.new"
elif [ ! -f "$NGINX_SITE" ]; then
    echo "Missing $NGINX_SITE and $APP_DIR/deploy/nginx.conf." >&2
    exit 1
fi

rm -f /etc/nginx/sites-enabled/default
restore_site
if ! nginx -t; then
    echo "Nginx rejected the production site. Fix the error above and re-run." >&2
    exit 1
fi
systemctl reload nginx 2>/dev/null || systemctl start nginx
trap - EXIT

echo
echo "TLS is configured for: https://$DOMAIN"
echo "Certificate: $CERT_DIR/fullchain.pem"
echo "Renewal:     certbot.timer ($(systemctl is-active certbot.timer 2>/dev/null || echo unknown))"
echo
echo "Check it with:"
echo "  curl -I https://$DOMAIN/"
echo "  curl https://$DOMAIN/health/"
