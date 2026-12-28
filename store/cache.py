"""Small cache helpers for data that rarely changes."""

from django.core.cache import cache


PUBLIC_CATEGORIES_KEY = 'cloud9:public-categories:v1'
PUBLIC_CATEGORIES_TIMEOUT = 300


def get_public_categories():
    """Return categories that currently have active products.

    The result is cached for five minutes and explicitly invalidated by
    Category/Product save and delete signals. Admin changes therefore show
    up right away in the handling worker and within five minutes at most
    across other worker processes (Render runs two gunicorn workers).
    """
    categories = cache.get(PUBLIC_CATEGORIES_KEY)
    if categories is None:
        from .models import Category

        categories = list(
            Category.objects.filter(products__is_active=True).distinct()
        )
        cache.set(
            PUBLIC_CATEGORIES_KEY,
            categories,
            timeout=PUBLIC_CATEGORIES_TIMEOUT,
        )
    return categories


def invalidate_public_categories():
    cache.delete(PUBLIC_CATEGORIES_KEY)
