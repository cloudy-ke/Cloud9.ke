"""SEO metadata, canonical URLs and JSON-LD for the storefront.

Everything here is derived from the current request host so the site works on
both the Render URL and the custom domain before DNS is switched.
"""

import json

from django.conf import settings
from django.templatetags.static import static
from django.utils.text import Truncator

SITE_NAME = 'cloud9.ke'
DEFAULT_TITLE = 'CLOUD9 KENYA | Elevated essentials'
DEFAULT_DESCRIPTION = (
    'Curated glass, grinders, CBD oils and accessories in Nairobi. '
    'Order on WhatsApp — 21+ only.'
)
DEFAULT_IMAGE = 'store/brand/cloud9-logo.webp'
DEFAULT_OG_IMAGE = 'store/brand/cloud9-logo.webp'

# Keep these titles aligned with the {% block title %} in each template.
PAGE_META = {
    'about': (
        'About CLOUD9 KENYA | Nairobi essentials',
        'CLOUD9 KENYA is a small curated catalogue in Nairobi for adults 21+, '
        'with WhatsApp-confirmed orders and discreet packing.',
    ),
    'contact': (
        'Contact CLOUD9 KENYA | WhatsApp support',
        'Reach CLOUD9 KENYA on WhatsApp for product questions, existing orders, '
        'delivery and pickup arrangements in Nairobi.',
    ),
    'delivery': (
        'Delivery & pickup | CLOUD9 KENYA',
        'Nairobi delivery and pickup by arrangement. Delivery fees and timing '
        'are confirmed on WhatsApp before dispatch.',
    ),
    'faq': (
        'FAQ | CLOUD9 KENYA',
        'Answers about ordering, WhatsApp confirmation, delivery, pickup, '
        'returns and the 21+ policy at CLOUD9 KENYA.',
    ),
    'terms': (
        'Terms of sale | CLOUD9 KENYA',
        'Plain-English terms for ordering from CLOUD9 KENYA: WhatsApp-confirmed '
        'orders, prices in KES and no online payments taken.',
    ),
    'privacy': (
        'Privacy policy | CLOUD9 KENYA',
        'How CLOUD9 KENYA collects, uses and protects account and order '
        'information, and how to request account deletion.',
    ),
    'returns': (
        'Returns & refunds | CLOUD9 KENYA',
        'What to do if an order arrives damaged, incorrect or missing, and how '
        'returns and refunds are handled on WhatsApp.',
    ),
    'age_policy': (
        '21+ policy | CLOUD9 KENYA',
        'CLOUD9 KENYA is for adults aged 21 and over. Entry and ordering are '
        'limited to customers who confirm they meet the age policy.',
    ),
}

NOINDEX_PREFIXES = (
    '/admin/',
    '/admin-panel/',
    '/age-check/',
    '/cart/',
    '/checkout/',
    '/health/',
    '/login/',
    '/logout/',
    '/orders/',
    '/password-reset/',
    '/profile/',
    '/register/',
)


def _absolute_static(request, path):
    return request.build_absolute_uri(static(path))


def _clean_description(text, fallback=DEFAULT_DESCRIPTION, limit=155):
    text = ' '.join((text or '').split())
    if not text:
        return fallback
    return Truncator(text).chars(limit)


def _jsonld(data):
    """Serialize JSON-LD safely for embedding in a <script> element."""
    return (
        json.dumps(data, ensure_ascii=False, separators=(',', ':'))
        .replace('<', '\\u003c')
        .replace('>', '\\u003e')
        .replace('&', '\\u0026')
    )


def _business_node(request):
    base = request.build_absolute_uri('/').rstrip('/')
    return {
        '@type': 'LocalBusiness',
        '@id': f'{base}/#business',
        'name': SITE_NAME,
        'alternateName': 'CLOUD9 KENYA',
        'url': f'{base}/',
        'logo': _absolute_static(request, DEFAULT_IMAGE),
        'description': DEFAULT_DESCRIPTION,
        'telephone': f'+{settings.WHATSAPP_NUMBER}',
        'address': {
            '@type': 'PostalAddress',
            'addressLocality': 'Nairobi',
            'addressCountry': 'KE',
        },
        'areaServed': {
            '@type': 'City',
            'name': 'Nairobi',
        },
        'currenciesAccepted': 'KES',
    }


def _website_node(request):
    base = request.build_absolute_uri('/').rstrip('/')
    return {
        '@type': 'WebSite',
        '@id': f'{base}/#website',
        'url': f'{base}/',
        'name': SITE_NAME,
        'inLanguage': 'en',
        'publisher': {'@id': f'{base}/#business'},
    }


def _site_jsonld(request, extra_nodes=None):
    graph = [_business_node(request), _website_node(request)]
    if extra_nodes:
        graph.extend(extra_nodes)
    return _jsonld({'@context': 'https://schema.org', '@graph': graph})


def _product_node(request, product):
    image_path = product.image or (
        product.gallery[0] if product.gallery else ''
    )
    images = []
    if image_path:
        images.append(_absolute_static(request, image_path))
    for extra in product.gallery or []:
        url = _absolute_static(request, extra)
        if url not in images:
            images.append(url)

    node = {
        '@type': 'Product',
        '@id': request.build_absolute_uri(product.get_absolute_url()) + '#product',
        'name': product.name,
        'description': product.description,
        'category': product.category.name,
        'url': request.build_absolute_uri(product.get_absolute_url()),
        'sku': product.slug,
        'brand': {'@type': 'Brand', 'name': SITE_NAME},
        'offers': {
            '@type': 'Offer',
            'url': request.build_absolute_uri(product.get_absolute_url()),
            'priceCurrency': 'KES',
            'price': f'{product.price:.2f}',
            'availability': (
                'https://schema.org/InStock'
                if product.in_stock
                else 'https://schema.org/OutOfStock'
            ),
            'seller': {
                '@type': 'Organization',
                'name': SITE_NAME,
                'url': request.build_absolute_uri('/'),
            },
        },
    }
    if images:
        node['image'] = images
    if product.badge:
        node['additionalProperty'] = {
            '@type': 'PropertyValue',
            'name': 'Badge',
            'value': product.badge,
        }
    return node


def build_seo(
    request,
    *,
    title=DEFAULT_TITLE,
    description=DEFAULT_DESCRIPTION,
    canonical_path=None,
    og_type='website',
    image_path=None,
    robots='index, follow',
    product=None,
):
    canonical_url = request.build_absolute_uri(
        canonical_path or request.path
    )
    image_url = _absolute_static(request, image_path or DEFAULT_OG_IMAGE)
    extra_nodes = [_product_node(request, product)] if product else None
    return {
        'title': title,
        'og_title': title,
        'description': _clean_description(description),
        'robots': robots,
        'canonical_url': canonical_url,
        'og_type': og_type,
        'image_url': image_url,
        'twitter_card': 'summary_large_image' if product else 'summary',
        'jsonld': _site_jsonld(request, extra_nodes),
    }


def product_seo(request, product):
    """SEO payload for a single product detail page."""
    image_path = product.image or (
        product.gallery[0] if product.gallery else ''
    )
    return build_seo(
        request,
        title=f'{product.name} | CLOUD9 KENYA',
        description=_clean_description(
            product.description,
            fallback=f'Buy {product.name} in Nairobi at CLOUD9 KENYA. '
                     'Order on WhatsApp — 21+ only.',
        ),
        canonical_path=product.get_absolute_url(),
        og_type='product',
        image_path=image_path or None,
        product=product,
    )


def category_seo(request, category, *, has_products=True, has_query=False):
    """SEO payload for a clean category landing page."""
    description = (category.description or '').strip()
    lead = f'{description} ' if description else ''
    description = (
        f'{lead}Shop {category.name.lower()} in Nairobi at CLOUD9 KENYA — '
        'WhatsApp-confirmed orders, 21+ only.'
    )
    robots = 'index, follow'
    if not has_products or has_query:
        robots = 'noindex, follow'
    return build_seo(
        request,
        title=f'{category.name} in Nairobi | CLOUD9 KENYA',
        description=description,
        canonical_path=category.get_absolute_url(),
        robots=robots,
    )


def seo_context(request):
    """Default SEO metadata for pages that do not override it in the view."""
    match = getattr(request, 'resolver_match', None)
    url_name = getattr(match, 'url_name', '') or ''
    path = request.path

    robots = 'index, follow'
    if path.startswith(NOINDEX_PREFIXES):
        robots = 'noindex, nofollow'
    elif url_name == 'product_list' and request.GET.get('q'):
        robots = 'noindex, follow'

    title, description = PAGE_META.get(
        url_name, (DEFAULT_TITLE, DEFAULT_DESCRIPTION)
    )
    canonical_path = '/'
    if url_name not in ('', 'product_list'):
        canonical_path = path

    return {
        'seo': build_seo(
            request,
            title=title,
            description=description,
            canonical_path=canonical_path,
            robots=robots,
        )
    }
