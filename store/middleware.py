"""Security headers that apply to both the storefront and Django admin."""

from django.conf import settings


class SecurityHeadersMiddleware:
    """Add a conservative CSP and browser capability restrictions."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        if 'Content-Security-Policy' not in response:
            directives = [
                "default-src 'self'",
                "base-uri 'self'",
                "object-src 'none'",
                "frame-ancestors 'none'",
                "form-action 'self'",
                # Django admin and the storefront still use some inline
                # styles/scripts, so keep those allowed for now.
                "script-src 'self' 'unsafe-inline'",
                "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
                "font-src 'self' data: https://fonts.gstatic.com",
                "img-src 'self' data: https://res.cloudinary.com",
                "connect-src 'self'",
                "media-src 'self'",
            ]
            if settings.SECURE_DEPLOYMENT:
                directives.append('upgrade-insecure-requests')
            response['Content-Security-Policy'] = '; '.join(directives)

        if 'Permissions-Policy' not in response:
            response['Permissions-Policy'] = (
                'camera=(), microphone=(), geolocation=(), payment=(), usb=()'
            )
        if 'X-Permitted-Cross-Domain-Policies' not in response:
            response['X-Permitted-Cross-Domain-Policies'] = 'none'

        if request.path.startswith(('/admin/', '/admin-panel/')):
            response['X-Robots-Tag'] = 'noindex, nofollow, noarchive'
            response['Cache-Control'] = 'no-store, private'

        return response
