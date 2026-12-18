from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from store.notifications import send_whatsapp_message, whatsapp_alerts_configured


class Command(BaseCommand):
    help = 'Send a test WhatsApp order alert to the configured owner number.'

    def handle(self, *args, **options):
        if not whatsapp_alerts_configured():
            raise CommandError(
                'WhatsApp alerts are not configured. Set GREENAPI_ID_INSTANCE, '
                'GREENAPI_API_TOKEN and WHATSAPP_ALERT_TO first.'
            )

        text = (
            '*CLOUD9 KENYA test alert*\n\n'
            'If you received this, WhatsApp order alerts are working.\n'
            f'Destination: +{settings.WHATSAPP_ALERT_TO.lstrip("+")}'
        )
        if not send_whatsapp_message(text):
            raise CommandError(
                'The test alert failed. Check the server log and your Green API '
                'instance status.'
            )

        self.stdout.write(self.style.SUCCESS('Test WhatsApp alert sent.'))
