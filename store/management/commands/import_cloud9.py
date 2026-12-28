import json
import re
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils.text import slugify

from store.cache import invalidate_public_categories
from store.models import Category, Product

BASE_URL = 'https://cloudy-ke.github.io/cloud9/'
PRODUCT_DATA_URL = urljoin(BASE_URL, 'js/products.js')
IMAGE_ROOT = settings.BASE_DIR / 'store' / 'static' / 'store' / 'products'
DEFAULT_STOCK = 12

CATEGORY_INFO = {
    'vaporizers': ('Vaporizers', 'Portable kits and discreet dry-herb vaporizers.'),
    'lighters': ('Lighters', 'Reliable ignition tools for everyday use.'),
    'grinders': ('Grinders', 'Plastic and metal herb grinders.'),
    'rolling-machines': ('Rolling Machines', 'Manual machines for a consistent roll.'),
    'rolling-trays': ('Rolling Trays', 'Tidy trays with raised edges.'),
    'rolling-kits': ('Rolling Kits', 'All-in-one bundles for a complete setup.'),
    'misc': ('Accessories', 'Cigarette holders, stash glasses, belts and more.'),
}

CATEGORY_EMOJI = {
    'vaporizers': '⚡',
    'lighters': '🔥',
    'grinders': '⚙️',
    'rolling-machines': '🌀',
    'rolling-trays': '🪵',
    'rolling-kits': '🎁',
    'misc': '🛍️',
}

JS_STRING = r'"(?:\\.|[^"\\])*"'


def fetch_text(url):
    request = Request(url, headers={'User-Agent': 'Mozilla/5.0 (Cloud9 import)'})
    with urlopen(request, timeout=30) as response:
        data = response.read()
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        return data.decode('cp1252')


def fetch_bytes(url):
    request = Request(url, headers={'User-Agent': 'Mozilla/5.0 (Cloud9 import)'})
    with urlopen(request, timeout=30) as response:
        return response.read()


def js_string(source, field):
    match = re.search(rf'\b{re.escape(field)}\s*:\s*({JS_STRING})', source)
    return json.loads(match.group(1)) if match else ''


def product_records(source):
    """Find top-level objects in js/products.js without executing JavaScript."""
    records = []
    for match in re.finditer(r'\{\s*id:\s*\d+,', source):
        start = match.start()
        depth = 0
        in_string = False
        escaped = False
        end = None
        for index in range(start, len(source)):
            char = source[index]
            if in_string:
                if escaped:
                    escaped = False
                elif char == '\\':
                    escaped = True
                elif char == '"':
                    in_string = False
                continue
            if char == '"':
                in_string = True
            elif char == '{':
                depth += 1
            elif char == '}':
                depth -= 1
                if depth == 0:
                    end = index + 1
                    break
        if end:
            records.append(source[start:end])
    return records


def parse_products(source):
    products = []
    for record in product_records(source):
        name = js_string(record, 'name')
        if not name:
            continue

        price_match = re.search(r'\bprice\s*:\s*(\d+(?:\.\d+)?)', record)
        images_match = re.search(r'\bimages\s*:\s*\[(.*?)\]', record, re.S)
        images = []
        if images_match:
            images = [json.loads(match.group(0)) for match in re.finditer(JS_STRING, images_match.group(1))]

        primary = js_string(record, 'image')
        if primary and primary not in images:
            images.insert(0, primary)

        products.append({
            'name': name,
            'slug': slugify(name),
            'category': js_string(record, 'category'),
            'price': price_match.group(1) if price_match else '0',
            'description': js_string(record, 'description'),
            'badge': js_string(record, 'badge'),
            'images': list(dict.fromkeys(images)),
        })
    return products


def relative_image_path(remote_path):
    parts = [part for part in Path(remote_path).parts if part not in ('', '.', '..')]
    if parts and parts[0] == 'images':
        parts = parts[1:]
    return Path(*parts)


class Command(BaseCommand):
    help = 'Import product names, prices, descriptions and photos from the public Cloud9 site'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Show what would change without writing anything')
        parser.add_argument('--skip-images', action='store_true', help='Update catalog data without downloading photos')
        parser.add_argument('--keep-extra', action='store_true', help='Leave products not found on the source site active')

    def handle(self, *args, **options):
        source = fetch_text(PRODUCT_DATA_URL)
        products = parse_products(source)
        if not products:
            raise CommandError('No products found in the public Cloud9 product data.')

        if options['dry_run']:
            for item in products:
                self.stdout.write(f"{item['name']:<28} KES {item['price']:<6} {len(item['images'])} photo(s)")
            self.stdout.write(self.style.WARNING('Dry run: nothing was written.'))
            return

        imported_slugs = set()
        image_count = 0

        for item in products:
            category_slug = item['category'] or 'misc'
            category_name, category_description = CATEGORY_INFO.get(
                category_slug, (category_slug.replace('-', ' ').title(), '')
            )
            category, _ = Category.objects.get_or_create(
                slug=category_slug,
                defaults={'name': category_name, 'description': category_description},
            )

            gallery = []
            if not options['skip_images']:
                for remote in item['images']:
                    relative = relative_image_path(remote)
                    if not relative.parts:
                        continue
                    destination = IMAGE_ROOT / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(fetch_bytes(urljoin(BASE_URL, remote)))
                    gallery.append('store/products/' + relative.as_posix())
                    image_count += 1

            existing = Product.objects.filter(slug=item['slug']).first()
            if gallery:
                image, images = gallery[0], gallery
            elif existing:
                image, images = existing.image, existing.gallery
            else:
                image, images = '', []

            defaults = {
                'category': category,
                'name': item['name'],
                'emoji': CATEGORY_EMOJI.get(category_slug, '🛍️'),
                'description': item['description'],
                'badge': item['badge'],
                'price': item['price'],
                'image': image,
                'gallery': images,
                'is_active': True,
            }
            product, created = Product.objects.update_or_create(slug=item['slug'], defaults=defaults)
            if created:
                product.stock = DEFAULT_STOCK
                product.save(update_fields=['stock'])
            imported_slugs.add(item['slug'])

        hidden = 0
        if not options['keep_extra']:
            hidden = Product.objects.exclude(slug__in=imported_slugs).update(is_active=False)
            invalidate_public_categories()

        self.stdout.write(self.style.SUCCESS(
            f'Imported {len(products)} products and {image_count} photos from Cloud9.ke. '
            f'Hid {hidden} product(s) not found on the source site.'
        ))
