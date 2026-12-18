"""Small, database-backed login throttle shared by store and admin sign-in."""

from datetime import timedelta
from hashlib import sha256
from ipaddress import ip_address as parse_ip
import logging

from django.conf import settings
from django.utils import timezone

from .models import LoginThrottle

logger = logging.getLogger(__name__)


def _valid_ip(value):
    try:
        return str(parse_ip(value.strip()))[:45]
    except (ValueError, AttributeError):
        return ''


def _client_ip(request):
    """Return the client address added by our trusted reverse proxy.

    Nginx sets X-Real-IP to the direct peer and appends that peer as the last
    X-Forwarded-For entry. The last entry cannot be forged by the caller, while
    the first entry can. Proxy headers are only trusted when the direct peer is
    local/private (the documented Nginx-on-localhost deployment); a directly
    exposed app falls back to REMOTE_ADDR so callers cannot spoof throttling.
    """
    remote = _valid_ip(request.META.get('REMOTE_ADDR', ''))
    if remote:
        address = parse_ip(remote)
        if not (address.is_loopback or address.is_private):
            return remote

    real_ip = _valid_ip(request.META.get('HTTP_X_REAL_IP', ''))
    if real_ip:
        return real_ip
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        last = _valid_ip(forwarded.split(',')[-1])
        if last:
            return last
    return remote


def _hash(value):
    return sha256(value.encode('utf-8')).hexdigest()


def _attempt_keys(request, username):
    ip_address = _client_ip(request)
    username = (username or '').strip().lower()
    keys = []
    if username:
        keys.append((
            _hash(f'user:{username}|{ip_address}'),
            settings.LOGIN_FAILURE_LIMIT,
            username,
            ip_address,
        ))
    if ip_address:
        keys.append((
            _hash(f'ip:{ip_address}'),
            settings.LOGIN_IP_FAILURE_LIMIT,
            '',
            ip_address,
        ))
    return keys


def lockout_until(request, username):
    """Return the latest active lock expiry for this username/IP pair."""
    now = timezone.now()
    keys = [key for key, _, _, _ in _attempt_keys(request, username)]
    if not keys:
        return None
    locks = list(
        LoginThrottle.objects.filter(
            key__in=keys, locked_until__gt=now
        ).values_list('locked_until', flat=True)
    )
    return max(locks, default=None)


def lockout_message(request, username):
    until = lockout_until(request, username)
    if not until:
        return None
    seconds = max(1, int((until - timezone.now()).total_seconds()))
    minutes = max(1, (seconds + 59) // 60)
    unit = 'minute' if minutes == 1 else 'minutes'
    return (
        f'Too many failed sign-in attempts. Try again in {minutes} {unit}.'
    )


def record_login_failure(request, username):
    """Count a failed attempt and lock the key once its limit is reached."""
    now = timezone.now()
    window = timedelta(seconds=settings.LOGIN_FAILURE_WINDOW)
    lock_for = timedelta(seconds=settings.LOGIN_LOCKOUT_DURATION)

    for key, limit, label, ip_address in _attempt_keys(request, username):
        record, _ = LoginThrottle.objects.get_or_create(
            key=key,
            defaults={'username': label, 'ip_address': ip_address},
        )
        if (
            not record.first_failure_at
            or now - record.first_failure_at > window
        ):
            record.failures = 1
            record.first_failure_at = now
            record.locked_until = None
        else:
            record.failures += 1

        if record.failures >= limit:
            record.locked_until = now + lock_for
            logger.warning(
                'Login lockout triggered for %s from %s',
                label or 'unknown username',
                ip_address or 'unknown ip',
            )
        record.username = label
        record.ip_address = ip_address
        record.save(update_fields=[
            'username', 'ip_address', 'failures', 'first_failure_at',
            'locked_until', 'updated_at',
        ])


def clear_login_failures(request, username):
    keys = [key for key, _, _, _ in _attempt_keys(request, username)]
    if keys:
        LoginThrottle.objects.filter(key__in=keys).delete()
