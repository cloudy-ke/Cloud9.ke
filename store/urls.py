from django.contrib.auth import views as auth_views
from django.contrib.sitemaps.views import sitemap
from django.urls import path, reverse_lazy

from . import views
from .sitemaps import PUBLIC_SITEMAPS

urlpatterns = [
    path('', views.product_list, name='product_list'),
    path('category/<slug:slug>/', views.category_view, name='category'),
    path('health/', views.health, name='health'),
    path('robots.txt', views.robots_txt, name='robots_txt'),
    path('sitemap.xml', sitemap, {
        'sitemaps': PUBLIC_SITEMAPS,
        'template_name': 'store/sitemap.xml',
    }, name='sitemap'),
    path('age-check/', views.age_gate, name='age_gate'),
    path('product/<slug:slug>/', views.product_detail, name='product_detail'),
    path('cart/add/<slug:slug>/', views.add_to_cart, name='add_to_cart'),
    path('cart/remove/<int:product_id>/', views.remove_from_cart, name='remove_from_cart'),
    path('cart/update/<int:product_id>/', views.update_cart_item, name='update_cart'),
    path('cart/', views.cart_view, name='cart'),
    path('cart/panel/', views.cart_panel, name='cart_panel'),
    path('checkout/', views.checkout, name='checkout'),
    path('checkout/whatsapp/<int:pk>/', views.whatsapp_checkout, name='whatsapp_checkout'),
    path('profile/', views.profile, name='profile'),
    path('profile/delete/', views.delete_account, name='delete_account'),
    path(
        'profile/delete/cancel/',
        views.cancel_deletion_request,
        name='cancel_deletion_request',
    ),
    path(
        'profile/password/',
        auth_views.PasswordChangeView.as_view(
            template_name='store/password_change_form.html',
            success_url=reverse_lazy('password_change_done'),
        ),
        name='password_change',
    ),
    path(
        'profile/password/done/',
        auth_views.PasswordChangeDoneView.as_view(
            template_name='store/password_change_done.html',
        ),
        name='password_change_done',
    ),
    path(
        'password-reset/',
        auth_views.PasswordResetView.as_view(
            template_name='store/password_reset_form.html',
            email_template_name='store/password_reset_email.html',
            subject_template_name='store/password_reset_subject.txt',
            success_url=reverse_lazy('password_reset_done'),
        ),
        name='password_reset',
    ),
    path(
        'password-reset/done/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='store/password_reset_done.html',
        ),
        name='password_reset_done',
    ),
    path(
        'password-reset/confirm/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='store/password_reset_confirm.html',
            success_url=reverse_lazy('password_reset_complete'),
        ),
        name='password_reset_confirm',
    ),
    path(
        'password-reset/complete/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='store/password_reset_complete.html',
        ),
        name='password_reset_complete',
    ),
    path('about/', views.about, name='about'),
    path('contact/', views.contact, name='contact'),
    path('delivery/', views.delivery, name='delivery'),
    path('faq/', views.faq, name='faq'),
    path('terms/', views.terms, name='terms'),
    path('privacy/', views.privacy, name='privacy'),
    path('returns/', views.returns, name='returns'),
    path('age-policy/', views.age_policy, name='age_policy'),
    path('orders/', views.order_list, name='order_list'),
    path('orders/<int:pk>/', views.order_detail, name='order_detail'),
    path('register/', views.register, name='register'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('admin-panel/login/', views.admin_login, name='admin_login'),
    path('admin-panel/', views.admin_dashboard, name='admin_dashboard'),
    path('admin-panel/orders/<int:pk>/status/', views.update_order_status, name='update_order_status'),
    path('admin-panel/products/<int:pk>/stock/', views.update_product_stock, name='update_product_stock'),
    path('admin-panel/products/<int:pk>/active/', views.toggle_product_active, name='toggle_product_active'),
    path(
        'admin-panel/deletions/<int:pk>/approve/',
        views.approve_account_deletion,
        name='approve_account_deletion',
    ),
    path(
        'admin-panel/deletions/<int:pk>/reject/',
        views.reject_account_deletion,
        name='reject_account_deletion',
    ),
]
