"""Owner-facing WhatsApp alerts for new orders."""

import json
import logging
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.urls import reverse

logger = logging.getLogger(__name__)


def _phone_digits(value):
    return re.sub(r'\D', '', value or '')


def whatsapp_alerts_configured():
    return bool(
        settings.GREENAPI_ID_INSTANCE.strip()
        and settings.GREENAPI_API_TOKEN.strip()
        and _phone_digits(settings.WHATSAPP_ALERT_TO)
    )


def _control_room_url():
    return f'{settings.SITE_URL}{reverse("admin_dashboard")}'


def build_order_alert_text(order):
    lines = [
        f'*New CLOUD9 KENYA order #{order.pk}*',
        f'Total: *KES {order.total:,.0f}*',
        '',
        f'Customer: {order.customer_name} ({order.user.username})',
        f'Delivery/pickup: {order.shipping_address}',
        f'Status: {order.get_status_display()}',
    ]
    if order.notes:
        lines.append(f'Notes: {order.notes}')
    lines.extend(['', '*Items*'])
    for item in order.items.all():
        lines.append(
            f'• {item.quantity} × {item.name} — KES {item.line_total:,.0f}'
        )
    lines.extend([
        '',
        f'Open the control room: {_control_room_url()}',
        'Confirm stock, payment and delivery with the customer on WhatsApp.',
    ])
    text = '\n'.join(lines)
    if len(text) > 3500:
        suffix = f'\n… open the control room for the full order: {_control_room_url()}'
        text = text[:3500 - len(suffix)].rstrip() + suffix
    return text


def send_whatsapp_message(text):
    """Send one WhatsApp text through the configured Green API instance."""
    if not whatsapp_alerts_configured():
        logger.warning(
            'WhatsApp alert not sent: set GREENAPI_ID_INSTANCE, '
            'GREENAPI_API_TOKEN and WHATSAPP_ALERT_TO.'
        )
        return False

    instance = settings.GREENAPI_ID_INSTANCE.strip()
    token = settings.GREENAPI_API_TOKEN.strip()
    url = f'{settings.GREENAPI_API_URL}/waInstance{instance}/sendMessage/{token}'
    payload = json.dumps({
        'chatId': f'{_phone_digits(settings.WHATSAPP_ALERT_TO)}@c.us',
        'message': text,
    }).encode('utf-8')
    request = Request(
        url,
        data=payload,
        headers={'Content-Type': 'application/json'},
        method='POST',
    )

    try:
        with urlopen(request, timeout=10) as response:
            status = getattr(response, 'status', 200)
            body = response.read().decode('utf-8', 'replace')
    except HTTPError as exc:
        detail = ''
        try:
            detail = exc.read().decode('utf-8', 'replace')[:300]
        except Exception:
            pass
        logger.error('WhatsApp alert failed with HTTP %s: %s', exc.code, detail)
        return False
    except URLError as exc:
        logger.error('WhatsApp alert could not reach Green API: %s', exc.reason)
        return False
    except Exception as exc:
        logger.error('WhatsApp alert failed: %s', type(exc).__name__)
        return False

    if status >= 400:
        logger.error('WhatsApp alert failed with HTTP %s: %s', status, body[:300])
        return False

    try:
        result = json.loads(body)
    except (TypeError, ValueError):
        result = {}

    if not result.get('idMessage'):
        logger.error(
            'WhatsApp alert got an unexpected response: %s', body[:300]
        )
        return False

    return True


def notify_new_order(order):
    """WhatsApp the shop owner about a newly saved order.

    Never raise: a failed alert must not roll back or break checkout.
    """
    if not whatsapp_alerts_configured():
        logger.warning(
            'New order #%s saved, but WhatsApp alerts are not configured. '
            'Open %s to see it. Set GREENAPI_ID_INSTANCE, GREENAPI_API_TOKEN '
            'and WHATSAPP_ALERT_TO to enable alerts.',
            order.pk,
            _control_room_url(),
        )
        return False

    if not send_whatsapp_message(build_order_alert_text(order)):
        logger.error('Could not send WhatsApp alert for order #%s', order.pk)
        return False

    logger.info(
        'Sent WhatsApp alert for order #%s to %s',
        order.pk,
        _phone_digits(settings.WHATSAPP_ALERT_TO),
    )
    return True
