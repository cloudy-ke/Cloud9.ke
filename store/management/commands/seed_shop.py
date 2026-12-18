from django.core.management.base import BaseCommand

from store.models import Category, Product


CATALOG = [
    ('Pipes & Glass', 'pipes-glass', 'Glass and ceramic pieces.', [
        ('Glass Hand Pipe', 'glass-hand-pipe', '🥃', 'Compact borosilicate hand pipe. Assorted colors.', '2400', 12),
        ('Mini Water Pipe', 'mini-water-pipe', '💧', 'Small water pipe with a removable bowl.', '5900', 5),
    ]),
    ('Vaporizers', 'vaporizers', 'Portable and desktop kits.', [
        ('Pocket Vaporizer Kit', 'pocket-vaporizer-kit', '⚡', 'Rechargeable portable kit with charger and case.', '6500', 7),
    ]),
    ('Rolling & Papers', 'rolling-papers', 'Papers, tips, and accessories.', [
        ('Rolling Papers 10-Pack', 'rolling-papers-10-pack', '📄', 'Ten packs of classic rolling papers.', '650', 40),
        ('Filter Tips 3-Pack', 'filter-tips-3-pack', '🧻', 'Three packs of unbleached filter tips.', '450', 35),
        ('Lighter 4-Pack', 'lighter-4-pack', '🔥', 'Four refillable utility lighters.', '900', 50),
    ]),
    ('Grinders', 'grinders', 'Grinders and prep tools.', [
        ('Metal Grinder', 'metal-grinder', '⚙️', 'Four-piece aluminum grinder with a kief chamber.', '1800', 20),
    ]),
    ('Storage', 'storage', 'Smell-resistant storage options.', [
        ('Smell-Proof Stash Jar', 'smell-proof-stash-jar', '🫙', 'Opaque, airtight jar with a carbon filter lid.', '1500', 25),
        ('Cleaning Kit', 'cleaning-kit', '🧽', 'Brushes, swabs, and solution for glassware.', '1400', 15),
    ]),
    ('Hemp & CBD', 'hemp-cbd', 'Hemp-derived items where permitted.', [
        ('Hemp Lip Balm', 'hemp-lip-balm', '💄', 'Hemp-seed-oil lip balm. External use only.', '800', 30),
        ('CBD Tincture 300mg', 'cbd-tincture-300mg', '🧴', 'Hemp-derived CBD tincture. Check local rules before ordering.', '3200', 10),
    ]),
    ('Apparel', 'apparel', 'Shop merch.', [
        ('Cloud9 Hoodie', 'cloud9-hoodie', '🧥', 'Heavyweight hoodie with a soft cloud mark.', '4500', 8),
        ('Cloud9 Cap', 'cloud9-cap', '🧢', 'Adjustable cotton cap, Nairobi-ready.', '2200', 14),
    ]),
]


class Command(BaseCommand):
    help = 'Seed or refresh the fallback catalog (KES prices)'

    def handle(self, *args, **options):
        for name, slug, description, products in CATALOG:
            category, _ = Category.objects.get_or_create(
                slug=slug,
                defaults={'name': name, 'description': description},
            )
            for product_name, product_slug, emoji, product_description, price, stock in products:
                Product.objects.update_or_create(
                    slug=product_slug,
                    defaults={
                        'category': category,
                        'name': product_name,
                        'emoji': emoji,
                        'description': product_description,
                        'price': price,
                        'stock': stock,
                    },
                )

        self.stdout.write(self.style.SUCCESS(
            f'Catalog synced: {len(CATALOG)} categories, '
            f'{sum(len(items) for _, _, _, items in CATALOG)} products.'
        ))
