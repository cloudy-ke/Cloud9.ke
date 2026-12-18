from django.contrib import admin
from .forms import ThrottledAdminAuthenticationForm
from .models import (
    AccountDeletionRequest,
    Category,
    Order,
    OrderItem,
    Product,
)

admin.site.site_header = 'CLOUD9 KENYA staff'
admin.site.site_title = 'CLOUD9 KENYA admin'
admin.site.index_title = 'Store administration'
admin.site.site_url = '/'
admin.site.login_form = ThrottledAdminAuthenticationForm
admin.site.login_template = 'admin/login.html'


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug')
    prepopulated_fields = {'slug': ('name',)}


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'price', 'stock', 'is_active')
    list_filter = ('category', 'is_active')
    list_editable = ('price', 'stock', 'is_active')
    prepopulated_fields = {'slug': ('name',)}
    search_fields = ('name', 'description')


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ('name', 'price', 'quantity')


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'status', 'total', 'created_at')
    list_filter = ('status', 'created_at')
    readonly_fields = ('user', 'total', 'customer_name', 'shipping_address', 'notes', 'created_at', 'updated_at')
    inlines = [OrderItemInline]

    def has_add_permission(self, request):
        # Orders are created by checkout so totals, items and stock stay in sync.
        return False


@admin.register(AccountDeletionRequest)
class AccountDeletionRequestAdmin(admin.ModelAdmin):
    """Read-only audit view. Decisions are made in the control room."""

    list_display = ('username', 'email', 'status', 'created_at', 'reviewed_by')
    list_filter = ('status', 'created_at')
    search_fields = ('username', 'email')
    readonly_fields = (
        'user', 'username', 'email', 'reason', 'status', 'admin_note',
        'created_at', 'reviewed_at', 'reviewed_by',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
