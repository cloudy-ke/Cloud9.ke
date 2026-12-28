import logging
from datetime import datetime, time, timedelta
from functools import wraps
from urllib.parse import quote, urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.views import LoginView, redirect_to_login
from django.db import connection, transaction
from django.db.models import Count, Q, Sum
from django.http import (
    Http404,
    HttpResponse,
    HttpResponseForbidden,
    HttpResponsePermanentRedirect,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from .cache import get_public_categories
from .cart import get_cart, save_cart
from .forms import (
    CheckoutForm,
    DeleteAccountForm,
    ProfileForm,
    RegisterForm,
    ThrottledAdminAuthenticationForm,
    ThrottledAuthenticationForm,
    UserDetailsForm,
)
from .models import (
    AccountDeletionRequest,
    Category,
    Order,
    OrderItem,
    Product,
    Profile,
)
from .notifications import notify_new_order, whatsapp_alerts_configured
from .seo import category_seo, product_seo

logger = logging.getLogger(__name__)
DELETED_ACCOUNT_USERNAME = 'deleted-account'

# Google recommends serving age-gated content to verified search crawlers
# without the gate so pages can be indexed. Only safe content reads are
# allowed through here; cart/order actions still require the age session.
SEARCH_CRAWLER_UA_MARKERS = (
    'googlebot',
    'google-inspectiontool',
    'bingbot',
    'duckduckbot',
)


def _is_search_crawler(request):
    if request.method not in ('GET', 'HEAD'):
        return False
    user_agent = request.META.get('HTTP_USER_AGENT', '').lower()
    return any(marker in user_agent for marker in SEARCH_CRAWLER_UA_MARKERS)


def age_verified(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if _is_search_crawler(request):
            return view_func(request, *args, **kwargs)
        if not request.session.get('age_verified'):
            gate = reverse('age_gate')
            return redirect(gate + '?' + urlencode({'next': request.get_full_path()}))
        return view_func(request, *args, **kwargs)

    return wrapper


@require_GET
def robots_txt(request):
    sitemap_url = request.build_absolute_uri(reverse('sitemap'))
    lines = [
        'User-agent: *',
        'Allow: /',
        'Disallow: /admin/',
        'Disallow: /admin-panel/',
        'Disallow: /age-check/',
        'Disallow: /cart/',
        'Disallow: /checkout/',
        'Disallow: /health/',
        'Disallow: /login/',
        'Disallow: /logout/',
        'Disallow: /orders/',
        'Disallow: /password-reset/',
        'Disallow: /profile/',
        'Disallow: /register/',
        '',
        f'Sitemap: {sitemap_url}',
        '',
    ]
    return HttpResponse(
        '\n'.join(lines), content_type='text/plain; charset=utf-8'
    )


def staff_required(view_func):
    """Send anonymous users to the staff login and customers back to the shop."""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(
                request.get_full_path(), reverse('admin_login')
            )
        if not request.user.is_staff:
            messages.error(request, 'Staff access only.')
            return redirect('product_list')
        return view_func(request, *args, **kwargs)

    return wrapper


def _safe_next_url(request, candidate, fallback=None):
    """Only allow same-host relative redirects from user-controlled input."""
    fallback = fallback or reverse('product_list')
    if not candidate:
        return fallback
    allowed_hosts = {request.get_host()}
    if url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts=allowed_hosts,
        require_https=request.is_secure(),
    ):
        return candidate
    return fallback


def age_gate(request):
    candidate = request.GET.get('next') or request.POST.get('next')
    next_url = _safe_next_url(request, candidate)
    if request.method == 'POST':
        if request.POST.get('confirm_age') == 'yes':
            request.session['age_verified'] = True
            return redirect(next_url)
        messages.error(request, 'You must confirm that you are 21 or older to continue.')
    return render(request, 'store/age_gate.html', {'next': next_url})


@age_verified
def product_list(request):
    # Old category links used /?category=slug; send them permanently to the
    # clean category URL so link equity lands on one canonical page.
    legacy_slug = request.GET.get('category')
    if legacy_slug:
        category = get_object_or_404(Category, slug=legacy_slug)
        target = category.get_absolute_url()
        params = request.GET.copy()
        params.pop('category', None)
        query_string = params.urlencode()
        if query_string:
            target = f'{target}?{query_string}'
        return HttpResponsePermanentRedirect(target)
    return _render_product_list(request)


@age_verified
def category_view(request, slug):
    category = get_object_or_404(Category, slug=slug)
    return _render_product_list(request, category=category)


def _render_product_list(request, category=None):
    products = Product.objects.filter(is_active=True).select_related('category')
    # Only show categories that can actually fill a shelf (Hick's law and
    # avoids thin, empty category pages in navigation). Cached until a
    # Category or Product is saved/deleted.
    categories = get_public_categories()

    if category is not None:
        products = products.filter(category=category)
        has_products = products.exists()

    query = request.GET.get('q', '').strip()
    if query:
        products = products.filter(
            Q(name__icontains=query) | Q(description__icontains=query)
        )

    context = {
        'products': products,
        'categories': categories,
        'active_category': category.slug if category else '',
        'active_category_obj': category,
        'query': query,
    }
    if category is not None:
        context['seo'] = category_seo(
            request,
            category,
            has_products=has_products,
            has_query=bool(query),
        )
    return render(request, 'store/product_list.html', context)


@age_verified
def product_detail(request, slug):
    product = get_object_or_404(
        Product.objects.select_related('category'), slug=slug, is_active=True
    )
    related = Product.objects.filter(
        is_active=True, category=product.category
    ).exclude(pk=product.pk).order_by('?')[:4]
    if len(related) < 4:
        remaining = 4 - len(related)
        extra = Product.objects.filter(
            is_active=True
        ).exclude(pk=product.pk).exclude(pk__in=[item.pk for item in related]).order_by('?')[:remaining]
        related = list(related) + list(extra)
    return render(request, 'store/product_detail.html', {
        'product': product,
        'related_products': related,
        'seo': product_seo(request, product),
    })


@age_verified
def add_to_cart(request, slug):
    if request.method != 'POST':
        return redirect('product_detail', slug=slug)

    product = get_object_or_404(Product, slug=slug, is_active=True)
    if not product.in_stock:
        messages.error(request, f'Sorry, {product.name} is out of stock.')
        return redirect('product_detail', slug=slug)

    try:
        quantity = int(request.POST.get('quantity', 1))
    except (TypeError, ValueError):
        quantity = 1

    cart = get_cart(request.session)
    key = str(product.pk)
    cart[key] = min(cart.get(key, 0) + max(1, quantity), product.stock)
    save_cart(request.session, cart)
    message = f'Added {product.name} to your bag.'
    messages.success(request, message)

    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({
            'ok': True,
            'message': message,
            'cart_count': sum(get_cart(request.session).values()),
        })
    return redirect('cart')


@age_verified
def remove_from_cart(request, product_id):
    if request.method == 'POST':
        cart = get_cart(request.session)
        cart.pop(str(product_id), None)
        save_cart(request.session, cart)
        messages.info(request, 'Item removed from your bag.')
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({
                'ok': True,
                'cart_count': sum(get_cart(request.session).values()),
            })
    return redirect('cart')


@age_verified
def update_cart_item(request, product_id):
    """Change a cart line's quantity; zero or less removes it."""
    if request.method != 'POST':
        return redirect('cart')

    cart = get_cart(request.session)
    key = str(product_id)
    if key not in cart:
        message = 'That item is no longer in your bag.'
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({
                'ok': False,
                'message': message,
                'cart_count': sum(cart.values()),
            })
        messages.info(request, message)
        return redirect('cart')

    product = get_object_or_404(Product, pk=product_id, is_active=True)
    current = cart[key]

    if 'delta' in request.POST:
        try:
            quantity = current + int(request.POST.get('delta', 0))
        except (TypeError, ValueError):
            quantity = current
    else:
        try:
            quantity = int(request.POST.get('quantity', current))
        except (TypeError, ValueError):
            quantity = current

    if product.stock < 1 or quantity < 1:
        cart.pop(key, None)
        message = f'{product.name} removed from your bag.'
    else:
        quantity = min(quantity, product.stock)
        cart[key] = quantity
        message = f'{product.name} quantity set to {quantity}.'

    save_cart(request.session, cart)
    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({
            'ok': True,
            'product_id': product.pk,
            'quantity': cart.get(key, 0),
            'cart_count': sum(cart.values()),
            'message': message,
        })
    messages.success(request, message)
    return redirect('cart')


def _cart_items(session):
    cart = get_cart(session)
    product_ids = [int(key) for key in cart if str(key).isdigit()]
    products = {
        str(product.pk): product
        for product in Product.objects.filter(pk__in=product_ids, is_active=True)
    }
    items = []
    total = 0
    for key, quantity in cart.items():
        product = products.get(key)
        if not product:
            continue
        quantity = min(quantity, product.stock)
        if quantity < 1:
            continue
        line_total = product.price * quantity
        items.append({'product': product, 'quantity': quantity, 'line_total': line_total})
        total += line_total
    save_cart(session, {str(item['product'].pk): item['quantity'] for item in items})
    return items, total


def build_order_whatsapp(order):
    """Return a prefilled WhatsApp link and message for an order."""
    lines = [
        f'New CLOUD9 KENYA order #{order.pk}',
        f'Name: {order.customer_name}',
        f'Delivery/pickup: {order.shipping_address}',
    ]
    if order.notes:
        lines.append(f'Notes: {order.notes}')
    lines.append('')
    lines.append('Items:')
    for item in order.items.all():
        lines.append(
            f'- {item.quantity} × {item.name} @ KES {item.price:.0f} '
            f'= KES {item.line_total:.0f}'
        )
    lines.append('')
    lines.append(f'TOTAL: KES {order.total:.0f}')
    lines.append('Please confirm availability and delivery.')
    message = '\n'.join(lines)
    url = f'https://wa.me/{settings.WHATSAPP_NUMBER}?text={quote(message)}'
    return url, message


@age_verified
def cart_panel(request):
    items, total = _cart_items(request.session)
    return render(request, 'store/partials/cart_panel.html', {
        'items': items,
        'total': total,
        'cart_count': sum(get_cart(request.session).values()),
    })


@age_verified
def cart_view(request):
    items, total = _cart_items(request.session)
    return render(request, 'store/cart.html', {
        'items': items, 'total': total, 'checkout_step': 1,
    })


@login_required
@age_verified
def checkout(request):
    items, total = _cart_items(request.session)
    if not items:
        messages.info(request, 'Your cart is empty.')
        return redirect('product_list')

    if request.method == 'POST':
        form = CheckoutForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                # Lock every cart product in one ordered query so concurrent
                # checkouts cannot oversell or deadlock each other.
                product_ids = sorted(item['product'].pk for item in items)
                locked_products = {
                    product.pk: product
                    for product in Product.objects.select_for_update()
                    .filter(pk__in=product_ids)
                    .order_by('pk')
                }
                for item in items:
                    current = locked_products.get(item['product'].pk)
                    if current is None or current.stock < item['quantity']:
                        available = current.stock if current else 0
                        name = current.name if current else item['product'].name
                        messages.error(
                            request,
                            f'Only {available} of {name} are left. Please update your cart.',
                        )
                        return redirect('cart')

                order = Order.objects.create(
                    user=request.user,
                    total=total,
                    customer_name=form.cleaned_data['customer_name'],
                    shipping_address=form.cleaned_data['shipping_address'],
                    notes=form.cleaned_data['notes'],
                )
                OrderItem.objects.bulk_create([
                    OrderItem(
                        order=order,
                        product=item['product'],
                        name=item['product'].name,
                        price=item['product'].price,
                        quantity=item['quantity'],
                    )
                    for item in items
                ])
                for item in items:
                    current = locked_products[item['product'].pk]
                    current.stock -= item['quantity']
                Product.objects.bulk_update(
                    list(locked_products.values()), ['stock']
                )

            # Send the owner alert only after the order is safely committed.
            transaction.on_commit(lambda: notify_new_order(order))

            request.session.pop('cart', None)
            messages.success(request, f'Order #{order.pk} saved. Send it on WhatsApp to complete.')
            return redirect('whatsapp_checkout', pk=order.pk)
    else:
        user_profile = Profile.objects.filter(user=request.user).first()
        form = CheckoutForm(initial={
            'customer_name': request.user.get_full_name() or request.user.username,
            'shipping_address': user_profile.address if user_profile else '',
        })

    return render(request, 'store/checkout.html', {
        'form': form, 'items': items, 'total': total, 'checkout_step': 2,
    })


@login_required
@age_verified
def whatsapp_checkout(request, pk):
    order = get_object_or_404(
        Order.objects.select_related('user').prefetch_related('items'), pk=pk
    )
    if order.user_id != request.user.pk and not request.user.is_staff:
        return HttpResponseForbidden('You do not have access to this order.')
    whatsapp_url, whatsapp_message = build_order_whatsapp(order)
    return render(request, 'store/whatsapp_checkout.html', {
        'order': order,
        'whatsapp_url': whatsapp_url,
        'whatsapp_message': whatsapp_message,
        'checkout_step': 3,
    })


@login_required
@age_verified
def order_list(request):
    orders = Order.objects.filter(user=request.user).prefetch_related('items')
    return render(request, 'store/order_list.html', {'orders': orders})


@login_required
@age_verified
def order_detail(request, pk):
    order = get_object_or_404(
        Order.objects.select_related('user').prefetch_related('items'), pk=pk
    )
    if order.user_id != request.user.pk and not request.user.is_staff:
        return HttpResponseForbidden('You do not have access to this order.')
    whatsapp_url, whatsapp_message = build_order_whatsapp(order)
    return render(request, 'store/order_detail.html', {
        'order': order,
        'whatsapp_url': whatsapp_url,
        'whatsapp_message': whatsapp_message,
    })


@login_required
@age_verified
def profile(request):
    user_profile, _ = Profile.objects.get_or_create(user=request.user)
    if request.method == 'POST':
        user_form = UserDetailsForm(request.POST, instance=request.user)
        profile_form = ProfileForm(request.POST, request.FILES, instance=user_profile)
        if user_form.is_valid() and profile_form.is_valid():
            user_form.save()
            profile_form.save()
            messages.success(request, 'Your profile has been updated ✓')
            return redirect('profile')
    else:
        user_form = UserDetailsForm(instance=request.user)
        profile_form = ProfileForm(instance=user_profile)

    return render(request, 'store/profile.html', {
        'user_form': user_form,
        'profile_form': profile_form,
        'profile': user_profile,
        'order_count': request.user.orders.count(),
        'deletion_request': request.user.deletion_requests.first(),
    })


def health(request):
    """Small public status endpoint for uptime checks and load balancers."""
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
        return JsonResponse({'status': 'ok'})
    except Exception:
        logger.exception('Health check failed')
        return JsonResponse({'status': 'error'}, status=503)


def _deleted_account_user():
    """A locked account that owns anonymised orders after a customer leaves."""
    user, created = User.objects.get_or_create(
        username=DELETED_ACCOUNT_USERNAME,
        defaults={'is_active': False},
    )
    if created:
        user.set_unusable_password()
        user.save(update_fields=['password'])
    return user


def _purge_user_account(user):
    """Remove a customer account while keeping anonymised order records."""
    with transaction.atomic():
        orders = Order.objects.filter(user=user)
        if orders.exists():
            orders.update(
                user=_deleted_account_user(),
                customer_name='Deleted customer',
                shipping_address='Removed at customer request',
                notes='',
            )
        profile = Profile.objects.filter(user=user).first()
        picture = profile.picture if profile else None
        if picture:
            try:
                picture.delete(save=False)
            except Exception:
                logger.warning(
                    'Could not delete profile picture for user %s', user.pk
                )
        user.delete()


@login_required
def delete_account(request):
    if request.user.is_staff:
        messages.error(request, 'Staff accounts cannot be deleted here.')
        return redirect('profile')

    pending_request = AccountDeletionRequest.objects.filter(
        user=request.user, status=AccountDeletionRequest.Status.PENDING
    ).first()
    if pending_request:
        messages.info(
            request,
            'Your deletion request is already waiting for admin approval.',
        )
        return redirect('profile')

    form = DeleteAccountForm(request.user, request.POST or None)
    if request.method == 'POST' and form.is_valid():
        AccountDeletionRequest.objects.create(
            user=request.user,
            username=request.user.username,
            email=request.user.email,
            reason=form.cleaned_data['reason'],
        )
        messages.success(
            request,
            'Your deletion request was sent. An admin will review it before '
            'your account is removed.',
        )
        return redirect('profile')

    return render(request, 'store/delete_account.html', {'form': form})


@login_required
@require_POST
def cancel_deletion_request(request):
    updated = AccountDeletionRequest.objects.filter(
        user=request.user, status=AccountDeletionRequest.Status.PENDING
    ).update(
        status=AccountDeletionRequest.Status.CANCELLED,
        reviewed_at=timezone.now(),
        admin_note='Cancelled by customer.',
    )
    if updated:
        messages.success(request, 'Your account deletion request was cancelled.')
    else:
        messages.info(request, 'There is no pending deletion request to cancel.')
    return redirect('profile')


# Trust and information pages stay public: customers should be able to read
# policies and delivery details before confirming the 21+ gate.
def about(request):
    return render(request, 'store/info/about.html')


def contact(request):
    return render(request, 'store/info/contact.html')


def delivery(request):
    return render(request, 'store/info/delivery.html')


def faq(request):
    return render(request, 'store/info/faq.html')


def terms(request):
    return render(request, 'store/info/terms.html')


def privacy(request):
    return render(request, 'store/info/privacy.html')


def returns(request):
    return render(request, 'store/info/returns.html')


def age_policy(request):
    return render(request, 'store/info/age_policy.html')


def register(request):
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            request.session['age_verified'] = True
            messages.success(request, f'Welcome, {user.username}!')
            return redirect('product_list')
    else:
        form = RegisterForm()
    return render(request, 'store/register.html', {'form': form})


@require_POST
def logout_view(request):
    was_staff = request.user.is_staff
    logout(request)
    messages.info(request, 'You have been logged out.')
    if was_staff:
        return redirect('admin_login')
    return redirect('product_list')


@staff_required
def admin_dashboard(request):
    orders = (
        Order.objects.select_related('user').prefetch_related('items')[:60]
    )
    products = list(
        Product.objects.select_related('category').order_by('stock', 'name')
    )
    low_stock = [
        product for product in products
        if product.is_active and product.stock <= 5
    ]
    is_ajax = request.headers.get('x-requested-with') == 'XMLHttpRequest'

    totals = Order.objects.aggregate(
        total_orders=Count('id'),
        revenue=Sum('total', filter=~Q(status=Order.Status.CANCELLED)),
        pending=Count(
            'id', filter=Q(status=Order.Status.PENDING)
        ),
    )
    revenue = totals['revenue'] or 0
    total_orders = totals['total_orders'] or 1

    status_counts = {
        row['status']: row['count']
        for row in Order.objects.values('status').annotate(count=Count('id'))
    }
    status_breakdown = []
    for value, label in Order.Status.choices:
        count = status_counts.get(value, 0)
        status_breakdown.append({
            'value': value,
            'label': label,
            'count': count,
            'percent': round(count / total_orders * 100),
        })

    today = timezone.localdate()
    tz = timezone.get_current_timezone()
    chart_days = []
    day_filters = {}
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        start = timezone.make_aware(
            datetime.combine(day, time.min), tz
        )
        end = timezone.make_aware(
            datetime.combine(day + timedelta(days=1), time.min), tz
        )
        key = f'day_{offset}'
        day_filters[key] = Count(
            'id', filter=Q(created_at__gte=start, created_at__lt=end)
        )
        chart_days.append((day, key))
    day_counts = Order.objects.aggregate(**day_filters)
    chart = [
        {
            'label': day.strftime('%a'),
            'date': day.strftime('%d %b'),
            'count': day_counts.get(key, 0),
        }
        for day, key in chart_days
    ]
    peak = max((day['count'] for day in chart), default=0) or 1
    for day in chart:
        day['height'] = max(8, round(day['count'] / peak * 100))

    top_products = OrderItem.objects.values('name').annotate(
        qty=Sum('quantity')
    ).order_by('-qty')[:5]

    pending_deletions = list(
        AccountDeletionRequest.objects.filter(
            status=AccountDeletionRequest.Status.PENDING
        ).select_related('user')
    )
    stats = {
        'orders': totals['total_orders'],
        'revenue': revenue,
        'pending': totals['pending'],
        'products': sum(1 for product in products if product.is_active),
        'low_stock': len(low_stock),
        'deletion_requests': len(pending_deletions),
    }

    context = {
        'orders': orders,
        'products': products,
        'low_stock': low_stock,
        'stats': stats,
        'statuses': Order.Status.choices,
        'status_breakdown': status_breakdown,
        'chart': chart,
        'top_products': top_products,
        'order_alerts_configured': whatsapp_alerts_configured(),
        'deletion_requests': pending_deletions,
        'recent_deletion_requests': AccountDeletionRequest.objects.exclude(
            status=AccountDeletionRequest.Status.PENDING
        ).select_related('user', 'reviewed_by')[:10],
    }
    if is_ajax:
        return render(request, 'store/partials/admin_metrics.html', context)
    return render(request, 'store/admin_dashboard.html', context)


@staff_required
def update_order_status(request, pk):
    if request.method == 'POST':
        order = get_object_or_404(Order, pk=pk)
        status = request.POST.get('status')
        if status in Order.Status.values:
            order.status = status
            order.save(update_fields=['status', 'updated_at'])
            message = f'Order #{order.pk} is now {order.get_status_display()}.'
            messages.success(request, message)
            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                return JsonResponse({
                    'ok': True,
                    'order_id': order.pk,
                    'status': status,
                    'label': order.get_status_display(),
                    'message': message,
                })
    return redirect('admin_dashboard')


@staff_required
def update_product_stock(request, pk):
    if request.method == 'POST':
        product = get_object_or_404(Product, pk=pk)
        try:
            stock = int(request.POST.get('stock', product.stock))
        except (TypeError, ValueError):
            stock = product.stock
        product.stock = max(0, min(stock, 9999))
        product.save(update_fields=['stock'])
        message = f'{product.name} stock set to {product.stock}.'
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'ok': True, 'stock': product.stock, 'message': message})
        messages.success(request, message)
    return redirect('admin_dashboard')


@staff_required
def toggle_product_active(request, pk):
    if request.method == 'POST':
        product = get_object_or_404(Product, pk=pk)
        product.is_active = not product.is_active
        product.save(update_fields=['is_active'])
        label = 'Live' if product.is_active else 'Hidden'
        message = f'{product.name} is now {label.lower()}.'
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'ok': True, 'is_active': product.is_active, 'label': label, 'message': message})
        messages.success(request, message)
    return redirect('admin_dashboard')


@staff_required
@require_POST
def approve_account_deletion(request, pk):
    deletion = get_object_or_404(AccountDeletionRequest, pk=pk)
    if deletion.status != AccountDeletionRequest.Status.PENDING:
        messages.info(request, 'That request has already been reviewed.')
        return redirect('admin_dashboard')

    target = deletion.user
    if target is not None and target.is_staff:
        messages.error(request, 'Staff accounts cannot be deleted here.')
        return redirect('admin_dashboard')

    username = deletion.username or (target.username if target else 'customer')
    with transaction.atomic():
        deletion.status = AccountDeletionRequest.Status.APPROVED
        deletion.reviewed_at = timezone.now()
        deletion.reviewed_by = request.user
        deletion.save(update_fields=[
            'status', 'reviewed_at', 'reviewed_by', 'username', 'email',
        ])
        if target is not None:
            _purge_user_account(target)

    messages.success(
        request, f'Account deletion approved for {username}.'
    )
    return redirect('admin_dashboard')


@staff_required
@require_POST
def reject_account_deletion(request, pk):
    deletion = get_object_or_404(AccountDeletionRequest, pk=pk)
    if deletion.status != AccountDeletionRequest.Status.PENDING:
        messages.info(request, 'That request has already been reviewed.')
        return redirect('admin_dashboard')

    deletion.status = AccountDeletionRequest.Status.REJECTED
    deletion.reviewed_at = timezone.now()
    deletion.reviewed_by = request.user
    deletion.admin_note = (request.POST.get('admin_note') or '').strip()[:1000]
    deletion.save(update_fields=[
        'status', 'reviewed_at', 'reviewed_by', 'admin_note',
    ])
    messages.success(
        request, f'Account deletion rejected for {deletion.username}.'
    )
    return redirect('admin_dashboard')


class AdminLoginView(LoginView):
    """Staff-only sign-in for the control room and Django admin hand-off."""

    template_name = 'store/admin_login.html'
    authentication_form = ThrottledAdminAuthenticationForm

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.is_staff:
            return redirect(self.get_success_url())
        return super().dispatch(request, *args, **kwargs)

    def get_success_url(self):
        return self.get_redirect_url() or reverse('admin_dashboard')

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(
            request=self.request,
            message=f'Signed in as {self.request.user.username}.',
        )
        return response


admin_login = AdminLoginView.as_view()
login_view = LoginView.as_view(
    template_name='store/login.html',
    authentication_form=ThrottledAuthenticationForm,
)
