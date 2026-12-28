from django.conf import settings
from django.contrib.auth.signals import user_logged_in
from django.core.validators import FileExtensionValidator
from django.db import models
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.urls import reverse

from .cache import invalidate_public_categories


class Category(models.Model):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'categories'

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse('category', args=[self.slug])


class Product(models.Model):
    category = models.ForeignKey(Category, related_name='products', on_delete=models.CASCADE)
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    emoji = models.CharField(max_length=12, default='🛍️')
    description = models.TextField(blank=True)
    badge = models.CharField(max_length=40, blank=True)
    image = models.CharField(max_length=255, blank=True)
    gallery = models.JSONField(default=list, blank=True)
    price = models.DecimalField(max_digits=8, decimal_places=2)
    stock = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        indexes = [
            models.Index(
                fields=['is_active', 'name'],
                name='product_active_name_idx',
            ),
            models.Index(
                fields=['category', 'is_active', 'name'],
                name='product_cat_active_name_idx',
            ),
            models.Index(
                fields=['is_active', 'stock'],
                name='product_active_stock_idx',
            ),
        ]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse('product_detail', args=[self.slug])

    @property
    def in_stock(self):
        return self.is_active and self.stock > 0


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        PAID = 'paid', 'Confirmed'
        FULFILLED = 'fulfilled', 'Fulfilled'
        CANCELLED = 'cancelled', 'Cancelled'

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='orders')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    customer_name = models.CharField(max_length=120)
    shipping_address = models.TextField()
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(
                fields=['user', '-created_at'],
                name='order_user_created_idx',
            ),
            models.Index(
                fields=['status', '-created_at'],
                name='order_status_created_idx',
            ),
            models.Index(
                fields=['-created_at'],
                name='order_created_idx',
            ),
        ]

    def __str__(self):
        return f'Order #{self.pk} — {self.user.username}'

    def item_count(self):
        return sum(item.quantity for item in self.items.all())

    def status_timeline(self):
        """Customer-facing progress derived from the current order status."""
        if self.status == self.Status.CANCELLED:
            return []
        confirmed = self.status in {self.Status.PAID, self.Status.FULFILLED}
        completed = self.status == self.Status.FULFILLED
        return [
            {
                'label': 'Order placed',
                'hint': 'We received your bag and saved the order.',
                'state': 'done',
            },
            {
                'label': 'Confirmed on WhatsApp',
                'hint': 'We check stock, then arrange payment, delivery or pickup.',
                'state': 'done' if confirmed else 'current',
            },
            {
                'label': 'Completed',
                'hint': 'Order delivered, collected or otherwise closed.',
                'state': 'done' if completed else ('current' if confirmed else 'todo'),
            },
        ]


class OrderItem(models.Model):
    order = models.ForeignKey(Order, related_name='items', on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, null=True, blank=True)
    name = models.CharField(max_length=120)
    price = models.DecimalField(max_digits=8, decimal_places=2)
    quantity = models.PositiveIntegerField()

    def __str__(self):
        return f'{self.quantity} × {self.name}'

    @property
    def line_total(self):
        return self.price * self.quantity


class AccountDeletionRequest(models.Model):
    """A customer-requested account deletion awaiting staff approval."""

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'
        CANCELLED = 'cancelled', 'Cancelled by customer'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='deletion_requests',
    )
    username = models.CharField(max_length=150)
    email = models.EmailField(blank=True)
    reason = models.TextField(blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    admin_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_deletion_requests',
    )

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(
                fields=['status', '-created_at'],
                name='deletion_status_created_idx',
            ),
            models.Index(
                fields=['-created_at'],
                name='deletion_created_idx',
            ),
        ]

    def __str__(self):
        return f'Deletion request for {self.username} ({self.get_status_display()})'

    @property
    def is_pending(self):
        return self.status == self.Status.PENDING


class LoginThrottle(models.Model):
    """Tracks failed sign-ins so repeated guesses can be locked out."""

    key = models.CharField(max_length=64, unique=True)
    username = models.CharField(max_length=150, blank=True)
    ip_address = models.CharField(max_length=45, blank=True)
    failures = models.PositiveIntegerField(default=0)
    first_failure_at = models.DateTimeField(null=True, blank=True)
    locked_until = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        label = self.username or self.ip_address or self.key[:10]
        return f'Login throttle for {label}'


class Profile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile'
    )
    phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)
    picture = models.FileField(
        upload_to='profiles/',
        blank=True,
        validators=[FileExtensionValidator(
            allowed_extensions=['jpg', 'jpeg', 'png', 'webp', 'gif']
        )],
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.user.username} profile'

    @property
    def initials(self):
        name = (self.user.get_full_name() or self.user.username).strip()
        return ''.join(part[0] for part in name.split()[:2]).upper() or '☁'


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def ensure_user_profile(sender, instance, created, **kwargs):
    if created:
        Profile.objects.get_or_create(user=instance)


@receiver([post_save, post_delete], sender=Category)
@receiver([post_save, post_delete], sender=Product)
def clear_public_categories_cache(sender, **kwargs):
    """Category navigation is derived from active products, so refresh it."""
    invalidate_public_categories()


@receiver(user_logged_in)
def set_role_session_expiry(sender, request, user, **kwargs):
    """Staff sessions expire sooner than customer sessions."""
    age = (
        settings.ADMIN_SESSION_AGE
        if user.is_staff
        else settings.CUSTOMER_SESSION_AGE
    )
    request.session.set_expiry(age)
