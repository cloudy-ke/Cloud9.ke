from decimal import Decimal

from django.db import migrations


# Catalog imported from the public Cloud9 product list. Product photos live in
# store/static/store/products/ and are served by WhiteNoise/collectstatic.
CATEGORIES = [
    {
        'name': 'Grinders',
        'slug': 'grinders',
        'description': 'Grinders and prep tools.',
    },
    {
        'name': 'Lighters',
        'slug': 'lighters',
        'description': 'Reliable ignition tools for everyday use.',
    },
    {
        'name': 'Accessories',
        'slug': 'misc',
        'description': 'Cigarette holders, stash glasses, belts and more.',
    },
    {
        'name': 'Rolling Kits',
        'slug': 'rolling-kits',
        'description': 'All-in-one bundles for a complete setup.',
    },
    {
        'name': 'Rolling Machines',
        'slug': 'rolling-machines',
        'description': 'Manual machines for a consistent roll.',
    },
    {
        'name': 'Rolling Trays',
        'slug': 'rolling-trays',
        'description': 'Tidy trays with raised edges.',
    },
    {
        'name': 'Vaporizers',
        'slug': 'vaporizers',
        'description': 'Portable and desktop kits.',
    },
]

PRODUCTS = [
    {
        'category': 'misc',
        'name': 'Cigarette Holder',
        'slug': 'cigarette-holder',
        'emoji': '🛍️',
        'description': 'Elegant cigarette holder with a premium metallic finish. Keeps your hands clean and the experience smoother.',
        'badge': '',
        'image': 'store/products/ciggerate_holder/ciggerate.jpeg',
        'gallery': ['store/products/ciggerate_holder/ciggerate.jpeg', 'store/products/ciggerate_holder/ciggerate1.jpeg', 'store/products/ciggerate_holder/ciggerate2.jpeg'],
        'price': '899.00',
        'stock': 12,
    },
    {
        'category': 'vaporizers',
        'name': 'Gpen - Dry Herb Vaporizer',
        'slug': 'gpen-dry-herb-vaporizer',
        'emoji': '⚡',
        'description': 'Premium dry herb vaporizer with durable aluminum body and transparent viewing window. Ultra-portable, discreet design perfect for on-the-go sessions.',
        'badge': 'Best Seller',
        'image': 'store/products/Gpen/Gpen.jpeg',
        'gallery': ['store/products/Gpen/Gpen.jpeg', 'store/products/Gpen/Gpen1.jpeg', 'store/products/Gpen/Gpen2.png', 'store/products/Gpen/GpenAI.png', 'store/products/Gpen/GpenAI1.png'],
        'price': '1999.00',
        'stock': 12,
    },
    {
        'category': 'lighters',
        'name': 'Gun Lighter',
        'slug': 'gun-lighter',
        'emoji': '🔥',
        'description': 'Sleek gun-style lighter with windproof flame and rugged metallic finish. A reliable ignition tool for every occasion.',
        'badge': 'New',
        'image': 'store/products/gun_lighter/gun.jpeg',
        'gallery': ['store/products/gun_lighter/gun.jpeg', 'store/products/gun_lighter/gun1.jpeg', 'store/products/gun_lighter/gun2.jpeg'],
        'price': '1799.00',
        'stock': 12,
    },
    {
        'category': 'grinders',
        'name': 'Metal Herb Grinder',
        'slug': 'metal-herb-grinder',
        'emoji': '⚙️',
        'description': 'Heavy-duty metal herb grinder with anodized finish. Sharp teeth, magnetic lid, and pollen catcher deliver a superior grind every time.',
        'badge': '',
        'image': 'store/products/metal_grinder/metal_grinder.jpeg',
        'gallery': ['store/products/metal_grinder/metal_grinder.jpeg', 'store/products/metal_grinder/metal_grinder1.jpeg', 'store/products/metal_grinder/metal_grinder2.jpeg'],
        'price': '1299.00',
        'stock': 12,
    },
    {
        'category': 'grinders',
        'name': 'Plastic Herb Grinder',
        'slug': 'plastic-herb-grinder',
        'emoji': '⚙️',
        'description': 'Lightweight and durable plastic herb grinder perfect for daily use. Sharp teeth grind material evenly and quickly.',
        'badge': '',
        'image': 'store/products/plastic_grinder/plastic_grinder.jpeg',
        'gallery': ['store/products/plastic_grinder/plastic_grinder.jpeg', 'store/products/plastic_grinder/plastic_grinder1.jpeg', 'store/products/plastic_grinder/plastic_grinder2.jpeg'],
        'price': '699.00',
        'stock': 12,
    },
    {
        'category': 'rolling-machines',
        'name': 'Plastic Rolling Machine',
        'slug': 'plastic-rolling-machine',
        'emoji': '🌀',
        'description': 'Lightweight plastic rolling machine for quick and consistent rolls. Durable build, easy to operate, and compact enough to carry anywhere.',
        'badge': '',
        'image': 'store/products/plastic_rolling_machine/rolling.jpeg',
        'gallery': ['store/products/plastic_rolling_machine/rolling.jpeg', 'store/products/plastic_rolling_machine/rolling1.jpeg', 'store/products/plastic_rolling_machine/rolling2.jpeg', 'store/products/plastic_rolling_machine/rolling3.jpeg'],
        'price': '799.00',
        'stock': 12,
    },
    {
        'category': 'rolling-kits',
        'name': 'Rolling Kit Full Bundle',
        'slug': 'rolling-kit-full-bundle',
        'emoji': '🎁',
        'description': 'The ultimate all-in-one starter bundle at KES 4,999 — includes: Scale, Grinder, Rolling Tray, Storage Can, Rolling Machine, Storage Pipes, Carry Bag, and Cigarette Holder. Everything you need in one package.',
        'badge': 'Bundle',
        'image': 'store/products/rolling_kit/rolling_kit.jpeg',
        'gallery': ['store/products/rolling_kit/rolling_kit.jpeg', 'store/products/rolling_kit/rolling_kit1.jpeg', 'store/products/rolling_kit/rolling_kit2.jpeg', 'store/products/rolling_kit/rolling_kit3.jpeg'],
        'price': '4999.00',
        'stock': 12,
    },
    {
        'category': 'rolling-machines',
        'name': 'Rolling Machine',
        'slug': 'rolling-machine',
        'emoji': '🌀',
        'description': 'Classic manual rolling machine that produces perfectly rolled joints every time. Adjustable tightness, compact and portable.',
        'badge': '',
        'image': 'store/products/rolling_machine/rolling.jpeg',
        'gallery': ['store/products/rolling_machine/rolling.jpeg', 'store/products/rolling_machine/rolling1.jpeg', 'store/products/rolling_machine/rolling2.jpeg'],
        'price': '1499.00',
        'stock': 12,
    },
    {
        'category': 'rolling-trays',
        'name': 'Rolling Tray',
        'slug': 'rolling-tray',
        'emoji': '🪵',
        'description': 'Spacious rolling tray with raised edges to contain every crumb. Sleek design, easy to clean, and perfect for home or on-the-go sessions.',
        'badge': '',
        'image': 'store/products/rolling_tray/rolling_tray.jpeg',
        'gallery': ['store/products/rolling_tray/rolling_tray.jpeg', 'store/products/rolling_tray/rolling_tray1.jpeg', 'store/products/rolling_tray/rolling_tray2.jpeg', 'store/products/rolling_tray/rolling_tray3.jpeg'],
        'price': '799.00',
        'stock': 12,
    },
    {
        'category': 'misc',
        'name': 'Stash Belt',
        'slug': 'stash-belt',
        'emoji': '🛍️',
        'description': 'Discreet stash belt with a secure hidden pocket. Wear it under your clothes — your items are safe, comfortable, and completely out of sight.',
        'badge': 'Stealth',
        'image': 'store/products/stash_belt/stash_belt1.jpeg',
        'gallery': ['store/products/stash_belt/stash_belt1.jpeg', 'store/products/stash_belt/stash_belt2.jpeg'],
        'price': '699.00',
        'stock': 12,
    },
    {
        'category': 'misc',
        'name': 'Stash Glasses',
        'slug': 'stash-glasses',
        'emoji': '🛍️',
        'description': 'Discreet stash glasses with a hidden compartment. Looks like an ordinary glass — keeps your items safely concealed right in plain sight.',
        'badge': 'Stealth',
        'image': 'store/products/stash_glasses/stash_glass.jpeg',
        'gallery': ['store/products/stash_glasses/stash_glass.jpeg', 'store/products/stash_glasses/stash_glass1.jpeg', 'store/products/stash_glasses/stash_glass2.jpeg'],
        'price': '1199.00',
        'stock': 12,
    },
]


def seed_catalog(apps, schema_editor):
    Category = apps.get_model('store', 'Category')
    Product = apps.get_model('store', 'Product')

    categories = {}
    for item in CATEGORIES:
        category, _ = Category.objects.get_or_create(
            slug=item['slug'],
            defaults={
                'name': item['name'],
                'description': item['description'],
            },
        )
        categories[item['slug']] = category

    for item in PRODUCTS:
        Product.objects.get_or_create(
            slug=item['slug'],
            defaults={
                'category': categories[item['category']],
                'name': item['name'],
                'emoji': item['emoji'],
                'description': item['description'],
                'badge': item['badge'],
                'image': item['image'],
                'gallery': item['gallery'],
                'price': Decimal(item['price']),
                'stock': item['stock'],
                'is_active': True,
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ('store', '0006_loginthrottle'),
    ]

    operations = [
        migrations.RunPython(seed_catalog, migrations.RunPython.noop),
    ]
