from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from .models import Category, Product


class StaticViewSitemap(Sitemap):
    """Public content pages only; private/account pages are excluded."""

    def items(self):
        return [
            'product_list',
            'about',
            'contact',
            'delivery',
            'faq',
            'terms',
            'privacy',
            'returns',
            'age_policy',
        ]

    def location(self, item):
        return reverse(item)

    def changefreq(self, item):
        return 'daily' if item == 'product_list' else 'monthly'

    def priority(self, item):
        return 1.0 if item == 'product_list' else 0.5


class CategorySitemap(Sitemap):
    """Only categories that actually have active products."""

    changefreq = 'weekly'
    priority = 0.6

    def items(self):
        return Category.objects.filter(
            products__is_active=True
        ).distinct()

    def location(self, obj):
        return obj.get_absolute_url()


class ProductSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.7

    def items(self):
        return Product.objects.filter(is_active=True)

    def location(self, obj):
        return obj.get_absolute_url()


PUBLIC_SITEMAPS = {
    'static': StaticViewSitemap,
    'categories': CategorySitemap,
    'products': ProductSitemap,
}
