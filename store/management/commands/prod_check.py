import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import get_connection
from django.core.management.base import BaseCommand
from django.db import connection

from store.models import Order, Product
from store.notifications import send_whatsapp_message, whatsapp_alerts_configured
from store.storage import _clean_cloudinary_url, _parse_cloudinary_url


def flag(value):
    """Print presence/shape only; never the secret itself."""
    if not value:
        return 'missing'
    return f'set(len={len(value)}, placeholder={"<" in value or "your_" in value.lower()})'


class Command(BaseCommand):
    help = 'Temporary sanitized production environment health check.'

    def handle(self, *args, **options):
        out = []
        # Database
        try:
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1')
            User = get_user_model()
            out.append(
                f'DB=ok users={User.objects.count()} products={Product.objects.count()} '
                f'orders={Order.objects.count()}'
            )
        except Exception as exc:
            out.append(f'DB=fail:{type(exc).__name__}')

        # Cloudinary
        raw = _clean_cloudinary_url(os.environ.get('CLOUDINARY_URL', ''))
        try:
            parsed = _parse_cloudinary_url(raw)
            placeholder = any(
                (v or '').startswith('<') or 'your_' in (v or '').lower()
                for v in (parsed.username, parsed.password)
            )
            out.append(
                f'CLOUDINARY=parsed placeholder={placeholder} '
                f'cloud={flag(parsed.hostname)} key={flag(parsed.username)} '
                f'secret={flag(parsed.password)}'
            )
        except Exception as exc:
            out.append(f'CLOUDINARY=invalid:{type(exc).__name__}')

        # WhatsApp / Green API
        configured = whatsapp_alerts_configured()
        out.append(
            f'GREENAPI configured={configured} '
            f'instance={flag(settings.GREENAPI_ID_INSTANCE.strip())} '
            f'token={flag(settings.GREENAPI_API_TOKEN.strip())} '
            f'dest={flag(settings.WHATSAPP_ALERT_TO)}'
        )
        if configured and '<' not in settings.GREENAPI_API_TOKEN and 'your_' not in settings.GREENAPI_API_TOKEN.lower():
            sent = send_whatsapp_message(
                '*CLOUD9 KENYA test alert*\n\n'
                'Final production check: WhatsApp order alerts are working.'
            )
            out.append(f'GREENAPI_TEST={"ok" if sent else "failed"}')
        else:
            out.append('GREENAPI_TEST=skipped')

        # Email / Brevo
        out.append(
            f'EMAIL backend={settings.EMAIL_BACKEND.rsplit(".", 1)[-1]} '
            f'host={settings.EMAIL_HOST or "missing"} port={settings.EMAIL_PORT} '
            f'tls={settings.EMAIL_USE_TLS} '
            f'user={flag(settings.EMAIL_HOST_USER)} '
            f'password={flag(settings.EMAIL_HOST_PASSWORD)} '
            f'from={flag(settings.DEFAULT_FROM_EMAIL)}'
        )
        try:
            conn = get_connection()
            conn.open()
            conn.close()
            out.append('EMAIL_SMTP_CONNECT=ok')
        except Exception as exc:
            out.append(f'EMAIL_SMTP_CONNECT=fail:{type(exc).__name__}')

        out.append(f'SITE_URL={settings.SITE_URL}')
        out.append(f'DEBUG={settings.DEBUG} SECURE={settings.SESSION_COOKIE_SECURE}')
        for line in out:
            self.stdout.write('PROD_CHECK ' + line)
