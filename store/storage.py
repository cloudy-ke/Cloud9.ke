"""Minimal Cloudinary storage backend for uploaded profile pictures.

Used when CLOUDINARY_URL is configured (Render's free tier has a temporary
disk, so uploads must live off-box). It only depends on the official
`cloudinary` SDK and Django's Storage API, avoiding the old
django-cloudinary-storage package whose collectstatic override breaks on
Django 6.1.

The stored database value is `folder/<random>.<ext>`. The matching Cloudinary
public id is `folder/<random>` (Cloudinary keeps the format separately).
"""

import os
import uuid
from pathlib import Path
from urllib.parse import urlparse

from django.core.exceptions import ImproperlyConfigured
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible


def _clean_cloudinary_url(url):
    """Tolerate dashboard copy/paste forms like ``CLOUDINARY_URL=...`` or quotes."""
    value = (url or '').strip()
    if value.lower().startswith('export '):
        value = value[7:].strip()
    if value.lower().startswith('cloudinary_url='):
        value = value.split('=', 1)[1].strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        value = value[1:-1].strip()
    return value


def _parse_cloudinary_url(url):
    parsed = urlparse(_clean_cloudinary_url(url))
    if (
        parsed.scheme != 'cloudinary'
        or not parsed.hostname
        or not parsed.username
        or not parsed.password
    ):
        raise ImproperlyConfigured(
            'CLOUDINARY_URL must look like cloudinary://API_KEY:API_SECRET@CLOUD_NAME.'
        )
    return parsed


def cloudinary_uploads_configured(url=None):
    """Return True only when CLOUDINARY_URL has real, non-placeholder values."""
    raw = _clean_cloudinary_url(url or os.environ.get('CLOUDINARY_URL', ''))
    if not raw:
        return False
    try:
        parsed = _parse_cloudinary_url(raw)
    except ImproperlyConfigured:
        return False
    for value in (parsed.hostname, parsed.username, parsed.password):
        value = (value or '').strip().lower()
        if (
            not value
            or value.startswith('<')
            or value.endswith('>')
            or 'your_' in value
            or value == 'replace_me'
        ):
            return False
    return True


def _split_name(name):
    """Return (public_id without extension, extension without dot)."""
    normalized = name.replace('\\', '/').lstrip('/')
    stem, ext = os.path.splitext(normalized)
    return stem, ext.lstrip('.')


@deconstructible
class CloudinaryMediaStorage(Storage):
    """Store media on Cloudinary using credentials from CLOUDINARY_URL."""

    def __init__(self, cloudinary_url=None):
        self._cloudinary_url = cloudinary_url

    def _configure(self):
        raw = _clean_cloudinary_url(
            self._cloudinary_url or os.environ.get('CLOUDINARY_URL', '')
        )
        parsed = _parse_cloudinary_url(raw)
        # The SDK auto-loads CLOUDINARY_URL on import, before our config call,
        # so make sure the environment holds the cleaned URL first.
        os.environ['CLOUDINARY_URL'] = raw
        import cloudinary

        cloudinary.config(
            cloud_name=parsed.hostname,
            api_key=parsed.username,
            api_secret=parsed.password,
            secure=True,
        )

    def get_available_name(self, name, max_length=None):
        # _save writes to a fresh random public id, so no probe is needed.
        # This also avoids a Cloudinary API call on every save.
        return name

    def _save(self, name, content, max_length=None):
        self._configure()
        import cloudinary.uploader

        folder = Path(name).parent.as_posix()
        if folder in ('.', ''):
            folder = 'profile-pictures'
        ext = Path(name).suffix.lower().lstrip('.')
        public_id = f'{folder}/{uuid.uuid4().hex}'
        if hasattr(content, 'seek'):
            content.seek(0)
        cloudinary.uploader.upload(
            content,
            public_id=public_id,
            resource_type='image',
            overwrite=False,
            invalidate=True,
        )
        return f'{public_id}.{ext}' if ext else public_id

    def url(self, name):
        if not name:
            return ''
        self._configure()
        import cloudinary.utils

        public_id, ext = _split_name(name)
        options = {'resource_type': 'image', 'secure': True}
        if ext:
            options['format'] = ext
        url, _options = cloudinary.utils.cloudinary_url(public_id, **options)
        return url

    def delete(self, name):
        if not name:
            return
        self._configure()
        import cloudinary.uploader

        public_id, _ext = _split_name(name)
        cloudinary.uploader.destroy(
            public_id, resource_type='image', invalidate=True
        )

    def exists(self, name):
        self._configure()
        import cloudinary.api
        from cloudinary.exceptions import NotFound

        public_id, _ext = _split_name(name)
        try:
            cloudinary.api.resource(public_id, resource_type='image')
            return True
        except NotFound:
            return False

    def size(self, name):
        self._configure()
        import cloudinary.api

        public_id, _ext = _split_name(name)
        resource = cloudinary.api.resource(public_id, resource_type='image')
        return int(resource.get('bytes', 0))
