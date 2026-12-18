from django.conf import settings

from .cart import get_cart


def cart_count(request):
    return {'cart_count': sum(get_cart(request.session).values())}


def site_info(request):
    return {
        'whatsapp_number': settings.WHATSAPP_NUMBER,
        'whatsapp_display': settings.WHATSAPP_DISPLAY,
        'whatsapp_url': f'https://wa.me/{settings.WHATSAPP_NUMBER}',
    }
