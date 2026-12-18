from django.core.management.base import BaseCommand, CommandError

from store.models import LoginThrottle


class Command(BaseCommand):
    help = 'Clear login lockouts for a username, an IP, or every visitor.'

    def add_arguments(self, parser):
        parser.add_argument('--username', help='Only clear records for this username.')
        parser.add_argument('--ip', help='Only clear records for this IP address.')
        parser.add_argument(
            '--all',
            action='store_true',
            help='Clear every lockout record. Use when nobody can sign in.',
        )

    def handle(self, *args, **options):
        username = (options.get('username') or '').strip()
        ip_address = (options.get('ip') or '').strip()
        if not options['all'] and not username and not ip_address:
            raise CommandError(
                'Choose --username, --ip, or --all so records are not cleared by accident.'
            )

        records = LoginThrottle.objects.all()
        if username:
            records = records.filter(username__iexact=username)
        if ip_address:
            records = records.filter(ip_address=ip_address)

        count = records.count()
        records.delete()
        self.stdout.write(
            self.style.SUCCESS(f'Cleared {count} login throttle record(s).')
        )
