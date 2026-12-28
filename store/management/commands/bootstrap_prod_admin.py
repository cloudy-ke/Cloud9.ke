from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    """One-time production bootstrap: create or reset the admin superuser."""

    help = "Ensure the production admin superuser exists with the bootstrap password."

    def handle(self, *args, **options):
        User = get_user_model()
        username = 'admin'
        password_hash = 'pbkdf2_sha256$1500000$P5EQJ9wrltPQAd8xU9DXpn$wqrkdv4DMvGPO2+JtTmajYHdaIDlEfI+AE0hisRO0MQ='
        user, created = User.objects.get_or_create(username=username)
        user.password = password_hash
        user.is_staff = True
        user.is_superuser = True
        user.is_active = True
        user.save()
        self.stdout.write(
            self.style.SUCCESS(f"Production superuser {username} ready (created={created}).")
        )
