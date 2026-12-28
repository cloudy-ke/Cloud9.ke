import json
import pathlib
from decimal import Decimal
from unittest.mock import patch
from urllib.error import URLError

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from .cache import get_public_categories
from .models import (
    AccountDeletionRequest,
    Category,
    LoginThrottle,
    Order,
    OrderItem,
    Product,
    Profile,
)
from .security import _client_ip


class ShopTests(TestCase):
    def setUp(self):
        cache.clear()
        category = Category.objects.create(name='Glass', slug='glass')
        self.product = Product.objects.create(
            category=category,
            name='Glass Pipe',
            slug='glass-pipe',
            price=Decimal('10.00'),
            stock=3,
        )
        self.client.post(reverse('age_gate'), {'confirm_age': 'yes'})

    def tearDown(self):
        cache.clear()

    def test_age_gate_blocks_shop(self):
        response = Client().get(reverse('product_list'))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response['Location'].startswith(reverse('age_gate')))

    def test_product_list_shows_product(self):
        response = self.client.get(reverse('product_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Glass Pipe')

    def test_seeded_catalog_is_visible(self):
        response = self.client.get(reverse('product_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Rolling Tray')
        self.assertContains(response, 'store/products/rolling_tray/rolling_tray.jpeg')

    def test_checkout_creates_order_and_reduces_stock(self):
        User.objects.create_user('buyer', password='testpass123')
        self.client.login(username='buyer', password='testpass123')

        self.client.post(reverse('add_to_cart', args=['glass-pipe']), {'quantity': 2})
        response = self.client.get(reverse('cart'))
        self.assertContains(response, 'Glass Pipe')

        response = self.client.post(reverse('checkout'), {
            'customer_name': 'Test Buyer',
            'shipping_address': '1 Test Street',
        })
        order = Order.objects.get()
        self.assertRedirects(response, reverse('whatsapp_checkout', args=[order.pk]))
        self.assertEqual(order.total, Decimal('20.00'))
        self.assertEqual(order.items.count(), 1)

        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 1)
        self.assertEqual(self.client.get(reverse('cart')).context['items'], [])

    def test_multi_item_checkout_reduces_each_stock_correctly(self):
        second = Product.objects.create(
            category=self.product.category,
            name='Second Pipe',
            slug='second-pipe',
            price=Decimal('20.00'),
            stock=7,
        )
        User.objects.create_user('multibuyer', password='testpass123')
        self.client.login(username='multibuyer', password='testpass123')
        self.client.post(reverse('add_to_cart', args=[self.product.slug]), {'quantity': 2})
        self.client.post(reverse('add_to_cart', args=[second.slug]), {'quantity': 3})

        response = self.client.post(reverse('checkout'), {
            'customer_name': 'Multi Buyer',
            'shipping_address': '2 Test Street',
        })

        self.assertEqual(response.status_code, 302)
        self.product.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(self.product.stock, 1)
        self.assertEqual(second.stock, 4)

    @override_settings(
        GREENAPI_ID_INSTANCE='12345',
        GREENAPI_API_TOKEN='secret-token',
        WHATSAPP_ALERT_TO='+254 700 000 000',
    )
    @patch('store.notifications.urlopen')
    def test_checkout_sends_whatsapp_alert(self, mock_urlopen):
        response_mock = mock_urlopen.return_value.__enter__.return_value
        response_mock.status = 200
        response_mock.read.return_value = b'{"idMessage":"msg-1"}'

        User.objects.create_user('alertbuyer', password='testpass123')
        self.client.login(username='alertbuyer', password='testpass123')
        self.client.post(reverse('add_to_cart', args=['glass-pipe']), {'quantity': 1})

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('checkout'), {
                'customer_name': 'Alert Buyer',
                'shipping_address': '3 Test Street',
            })

        order = Order.objects.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(mock_urlopen.call_count, 1)
        request = mock_urlopen.call_args.args[0]
        self.assertEqual(
            request.full_url,
            'https://api.green-api.com/waInstance12345/sendMessage/secret-token',
        )
        payload = json.loads(request.data.decode())
        self.assertEqual(payload['chatId'], '254700000000@c.us')
        self.assertIn(f'New CLOUD9 KENYA order #{order.pk}', payload['message'])
        self.assertIn('Glass Pipe', payload['message'])
        self.assertIn('3 Test Street', payload['message'])

    @override_settings(
        GREENAPI_ID_INSTANCE='12345',
        GREENAPI_API_TOKEN='secret-token',
        WHATSAPP_ALERT_TO='254700000000',
    )
    @patch('store.notifications.urlopen', side_effect=URLError('offline'))
    def test_whatsapp_alert_failure_does_not_break_checkout(self, mock_urlopen):
        User.objects.create_user('failbuyer', password='testpass123')
        self.client.login(username='failbuyer', password='testpass123')
        self.client.post(reverse('add_to_cart', args=['glass-pipe']), {'quantity': 1})

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('checkout'), {
                'customer_name': 'Fail Buyer',
                'shipping_address': '5 Test Street',
            })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(mock_urlopen.call_count, 1)

    @override_settings(
        GREENAPI_ID_INSTANCE='',
        GREENAPI_API_TOKEN='',
        WHATSAPP_ALERT_TO='254700000000',
    )
    @patch('store.notifications.urlopen')
    def test_order_alert_skipped_without_whatsapp_credentials(self, mock_urlopen):
        User.objects.create_user('quietbuyer', password='testpass123')
        self.client.login(username='quietbuyer', password='testpass123')
        self.client.post(reverse('add_to_cart', args=['glass-pipe']), {'quantity': 1})

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('checkout'), {
                'customer_name': 'Quiet Buyer',
                'shipping_address': '4 Test Street',
            })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(mock_urlopen.call_count, 0)

    def test_profile_created_and_editable(self):
        user = User.objects.create_user('profiled', password='testpass123')
        self.assertTrue(Profile.objects.filter(user=user).exists())
        self.client.login(username='profiled', password='testpass123')

        response = self.client.get(reverse('profile'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'profile-form')

        response = self.client.post(reverse('profile'), {
            'first_name': 'Profile',
            'last_name': 'Tester',
            'email': 'profile@example.com',
            'phone': '+254700000001',
            'address': 'Kilimani, Nairobi',
        })
        self.assertRedirects(response, reverse('profile'))
        user.refresh_from_db()
        self.assertEqual(user.get_full_name(), 'Profile Tester')
        self.assertEqual(user.profile.phone, '+254700000001')
        self.assertEqual(user.profile.address, 'Kilimani, Nairobi')

    def test_health_endpoint_reports_ok(self):
        response = self.client.get(reverse('health'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok'})

    def test_customer_can_change_password(self):
        user = User.objects.create_user('changepass', password='oldpass123')
        self.client.force_login(user)
        response = self.client.post(reverse('password_change'), {
            'old_password': 'oldpass123',
            'new_password1': 'NewCloud9!2026',
            'new_password2': 'NewCloud9!2026',
        })
        self.assertRedirects(response, reverse('password_change_done'))
        user.refresh_from_db()
        self.assertTrue(user.check_password('NewCloud9!2026'))

    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'
    )
    def test_password_reset_sends_email(self):
        User.objects.create_user(
            'resetme', email='reset@example.com', password='testpass123'
        )
        response = self.client.post(reverse('password_reset'), {
            'email': 'reset@example.com',
        })
        self.assertRedirects(response, reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('/password-reset/confirm/', mail.outbox[0].body)

    def test_customer_deletion_request_waits_for_admin(self):
        user = User.objects.create_user('leaveme', password='testpass123')
        user_pk = user.pk
        self.client.force_login(user)
        response = self.client.post(reverse('delete_account'), {
            'password': 'testpass123',
            'reason': 'Moving away',
            'confirm': 'on',
        })
        self.assertRedirects(response, reverse('profile'))
        self.assertTrue(User.objects.filter(pk=user_pk).exists())
        deletion = AccountDeletionRequest.objects.get(user=user)
        self.assertEqual(deletion.status, AccountDeletionRequest.Status.PENDING)
        self.assertEqual(deletion.reason, 'Moving away')

    def test_customer_cannot_create_duplicate_pending_request(self):
        user = User.objects.create_user('leaveme1', password='testpass123')
        AccountDeletionRequest.objects.create(
            user=user, username=user.username
        )
        self.client.force_login(user)
        response = self.client.post(reverse('delete_account'), {
            'password': 'testpass123',
            'confirm': 'on',
        })
        self.assertRedirects(response, reverse('profile'))
        self.assertEqual(
            AccountDeletionRequest.objects.filter(
                user=user, status=AccountDeletionRequest.Status.PENDING
            ).count(),
            1,
        )

    def test_customer_can_cancel_pending_deletion(self):
        user = User.objects.create_user('leavecancel', password='testpass123')
        deletion = AccountDeletionRequest.objects.create(
            user=user, username=user.username
        )
        self.client.force_login(user)
        response = self.client.post(reverse('cancel_deletion_request'))
        self.assertRedirects(response, reverse('profile'))
        deletion.refresh_from_db()
        self.assertEqual(
            deletion.status, AccountDeletionRequest.Status.CANCELLED
        )
        self.assertTrue(User.objects.filter(pk=user.pk).exists())

    def test_profile_shows_pending_deletion_request(self):
        user = User.objects.create_user('leaveview', password='testpass123')
        AccountDeletionRequest.objects.create(
            user=user, username=user.username, reason='No longer needed'
        )
        self.client.force_login(user)
        response = self.client.get(reverse('profile'))
        self.assertContains(response, 'waiting for admin approval')
        self.assertContains(response, 'Cancel deletion request')

    def test_admin_dashboard_shows_pending_deletion_request(self):
        customer = User.objects.create_user(
            'leavequeue', password='testpass123'
        )
        AccountDeletionRequest.objects.create(
            user=customer, username=customer.username, reason='Please remove me'
        )
        staff = User.objects.create_user(
            'queueadmin', password='testpass123', is_staff=True
        )
        self.client.force_login(staff)
        response = self.client.get(reverse('admin_dashboard'))
        self.assertContains(response, 'Account deletions')
        self.assertContains(response, 'leavequeue')
        self.assertContains(response, 'Approve &amp; delete')

    def test_admin_approval_deletes_account_and_anonymises_orders(self):
        customer = User.objects.create_user(
            'leaveme2', password='testpass123'
        )
        order = Order.objects.create(
            user=customer,
            total=Decimal('20.00'),
            customer_name='Private Name',
            shipping_address='Private Address',
            notes='Private note',
        )
        deletion = AccountDeletionRequest.objects.create(
            user=customer, username=customer.username, email='private@example.com'
        )
        staff = User.objects.create_user(
            'approver', password='testpass123', is_staff=True
        )
        self.client.force_login(staff)
        response = self.client.post(
            reverse('approve_account_deletion', args=[deletion.pk])
        )
        self.assertRedirects(response, reverse('admin_dashboard'))
        self.assertFalse(User.objects.filter(username='leaveme2').exists())
        order.refresh_from_db()
        self.assertEqual(order.user.username, 'deleted-account')
        self.assertEqual(order.customer_name, 'Deleted customer')
        self.assertEqual(order.shipping_address, 'Removed at customer request')
        self.assertEqual(order.notes, '')
        deletion.refresh_from_db()
        self.assertEqual(
            deletion.status, AccountDeletionRequest.Status.APPROVED
        )
        self.assertEqual(deletion.username, 'leaveme2')
        self.assertIsNone(deletion.user)
        self.assertEqual(deletion.reviewed_by, staff)

    def test_admin_rejection_keeps_account(self):
        customer = User.objects.create_user(
            'leavestay', password='testpass123'
        )
        deletion = AccountDeletionRequest.objects.create(
            user=customer, username=customer.username
        )
        staff = User.objects.create_user(
            'rejecter', password='testpass123', is_staff=True
        )
        self.client.force_login(staff)
        response = self.client.post(
            reverse('reject_account_deletion', args=[deletion.pk]),
            {'admin_note': 'Please contact us about your open order.'},
        )
        self.assertRedirects(response, reverse('admin_dashboard'))
        self.assertTrue(User.objects.filter(pk=customer.pk).exists())
        deletion.refresh_from_db()
        self.assertEqual(
            deletion.status, AccountDeletionRequest.Status.REJECTED
        )
        self.assertEqual(
            deletion.admin_note,
            'Please contact us about your open order.',
        )

    def test_non_staff_cannot_approve_deletion(self):
        customer = User.objects.create_user(
            'sneaky', password='testpass123'
        )
        deletion = AccountDeletionRequest.objects.create(
            user=customer, username=customer.username
        )
        self.client.force_login(customer)
        response = self.client.post(
            reverse('approve_account_deletion', args=[deletion.pk])
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(pk=customer.pk).exists())
        deletion.refresh_from_db()
        self.assertEqual(
            deletion.status, AccountDeletionRequest.Status.PENDING
        )

    def test_delete_account_requires_correct_password(self):
        user = User.objects.create_user('stayhere', password='testpass123')
        self.client.force_login(user)
        response = self.client.post(reverse('delete_account'), {
            'password': 'wrong-password',
            'confirm': 'on',
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(User.objects.filter(pk=user.pk).exists())
        self.assertFalse(
            AccountDeletionRequest.objects.filter(user=user).exists()
        )

    def test_staff_cannot_delete_own_account_from_storefront(self):
        staff = User.objects.create_user(
            'staffdelete', password='testpass123', is_staff=True
        )
        self.client.force_login(staff)
        response = self.client.post(reverse('delete_account'), {
            'password': 'testpass123',
            'confirm': 'on',
        })
        self.assertRedirects(response, reverse('profile'))
        self.assertTrue(User.objects.filter(pk=staff.pk).exists())
        self.assertFalse(
            AccountDeletionRequest.objects.filter(user=staff).exists()
        )

    def test_customer_cannot_view_someone_elses_order(self):
        owner = User.objects.create_user('owner', password='testpass123')
        other = User.objects.create_user('other', password='testpass123')
        order = Order.objects.create(
            user=owner,
            total=Decimal('10.00'),
            customer_name='Owner',
            shipping_address='1 Test Street',
        )
        self.client.login(username='other', password='testpass123')
        response = self.client.get(reverse('order_detail', args=[order.pk]))
        self.assertEqual(response.status_code, 403)

    def test_admin_dashboard_requires_staff(self):
        User.objects.create_user('customer', password='testpass123')
        self.client.login(username='customer', password='testpass123')
        response = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(response.status_code, 302)

        staff = User.objects.create_user('staff', password='testpass123', is_staff=True)
        self.client.login(username='staff', password='testpass123')
        response = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(response.status_code, 200)

    def test_admin_ajax_controls(self):
        staff = User.objects.create_user('staff2', password='testpass123', is_staff=True)
        self.client.login(username='staff2', password='testpass123')

        order = Order.objects.create(
            user=staff,
            total=Decimal('10.00'),
            customer_name='Staff Order',
            shipping_address='1 Test Street',
        )
        response = self.client.post(
            reverse('update_order_status', args=[order.pk]),
            {'status': 'paid'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'paid')

        response = self.client.post(
            reverse('update_product_stock', args=[self.product.pk]),
            {'stock': 9},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(response.json()['stock'], 9)

        response = self.client.post(
            reverse('toggle_product_active', args=[self.product.pk]),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertFalse(response.json()['is_active'])

        response = self.client.get(
            reverse('admin_dashboard'),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertContains(response, 'Order pulse')

    def test_age_gate_rejects_external_next(self):
        response = self.client.post(reverse('age_gate'), {
            'confirm_age': 'yes',
            'next': 'https://evil.example/steal',
        })
        self.assertRedirects(
            response, reverse('product_list'), fetch_redirect_response=False
        )

    def test_cart_panel_requires_age_verification(self):
        response = Client().get(reverse('cart_panel'))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response['Location'].startswith(reverse('age_gate')))

    def test_logout_requires_post(self):
        User.objects.create_user('logoutuser', password='testpass123')
        self.client.login(username='logoutuser', password='testpass123')
        self.assertEqual(self.client.get(reverse('logout')).status_code, 405)

    def test_staff_logout_returns_to_staff_login(self):
        User.objects.create_user(
            'stafflogout', password='testpass123', is_staff=True
        )
        self.client.login(username='stafflogout', password='testpass123')
        response = self.client.post(reverse('logout'))
        self.assertRedirects(
            response, reverse('admin_login'), fetch_redirect_response=False
        )
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_login_throttle_trusts_last_forwarded_address(self):
        request = RequestFactory().post(reverse('login'))
        request.META['HTTP_X_FORWARDED_FOR'] = (
            '203.0.113.9, 198.51.100.7'
        )
        request.META['REMOTE_ADDR'] = '127.0.0.1'
        self.assertEqual(_client_ip(request), '198.51.100.7')

        request.META['HTTP_X_REAL_IP'] = '198.51.100.8'
        self.assertEqual(_client_ip(request), '198.51.100.8')

    def test_login_throttle_ignores_proxy_headers_when_exposed(self):
        request = RequestFactory().post(reverse('login'))
        request.META['REMOTE_ADDR'] = '8.8.8.8'
        request.META['HTTP_X_REAL_IP'] = '198.51.100.8'
        request.META['HTTP_X_FORWARDED_FOR'] = '198.51.100.8'
        self.assertEqual(_client_ip(request), '8.8.8.8')

    def test_throttled_form_accepts_positional_request(self):
        from .forms import ThrottledAuthenticationForm

        request = RequestFactory().post(reverse('login'))
        form = ThrottledAuthenticationForm(
            request, {'username': 'someone', 'password': 'secret'}
        )
        self.assertIs(form.request, request)
        self.assertIn('username', form.fields)

    def test_admin_login_ignores_external_next(self):
        User.objects.create_user(
            'safe-next', password='testpass123', is_staff=True
        )
        response = self.client.post(
            reverse('admin_login') + '?next=https://evil.example/steal',
            {'username': 'safe-next', 'password': 'testpass123'},
        )
        self.assertRedirects(
            response, reverse('admin_dashboard'), fetch_redirect_response=False
        )

    def test_admin_login_page_is_branded_and_staff_only(self):
        response = Client().get(reverse('admin_login'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Admin sign in')
        self.assertContains(response, 'Staff only')
        self.assertContains(response, 'Customer login')

    def test_staff_login_redirects_to_control_room(self):
        User.objects.create_user(
            'stafflogin', password='testpass123', is_staff=True
        )
        response = self.client.post(reverse('admin_login'), {
            'username': 'stafflogin',
            'password': 'testpass123',
        })
        self.assertRedirects(response, reverse('admin_dashboard'))
        self.assertEqual(
            int(self.client.session['_auth_user_id']),
            User.objects.get(username='stafflogin').pk,
        )
        self.assertLessEqual(self.client.session.get_expiry_age(), 28800)

    def test_non_staff_cannot_use_admin_login(self):
        User.objects.create_user(
            'notstaff', password='testpass123', is_staff=False
        )
        response = self.client.post(reverse('admin_login'), {
            'username': 'notstaff',
            'password': 'testpass123',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'staff account')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_admin_login_locks_after_repeated_failures(self):
        User.objects.create_user(
            'lockedstaff', password='testpass123', is_staff=True
        )
        for _ in range(5):
            response = self.client.post(reverse('admin_login'), {
                'username': 'lockedstaff',
                'password': 'wrong-password',
            })
        self.assertContains(response, 'Too many failed sign-in attempts')
        response = self.client.post(reverse('admin_login'), {
            'username': 'lockedstaff',
            'password': 'testpass123',
        })
        self.assertContains(response, 'Too many failed sign-in attempts')
        self.assertNotIn('_auth_user_id', self.client.session)
        LoginThrottle.objects.all().delete()

    def test_anonymous_admin_access_redirects_to_staff_login(self):
        response = Client().get(reverse('admin_dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            response['Location'].startswith(reverse('admin_login'))
        )

    def test_django_admin_login_uses_store_branding(self):
        response = Client().get('/admin/login/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Django administration')
        self.assertContains(response, 'Control room sign in')

    def test_django_admin_login_is_throttled(self):
        User.objects.create_user(
            'djangolocked', password='testpass123', is_staff=True
        )
        for _ in range(5):
            response = self.client.post('/admin/login/', {
                'username': 'djangolocked',
                'password': 'wrong-password',
                'next': '/admin/',
            })
        self.assertContains(response, 'Too many failed sign-in attempts')
        response = self.client.post('/admin/login/', {
            'username': 'djangolocked',
            'password': 'testpass123',
            'next': '/admin/',
        })
        self.assertContains(response, 'Too many failed sign-in attempts')
        self.assertNotIn('_auth_user_id', self.client.session)
        LoginThrottle.objects.all().delete()

    def test_security_headers_are_present(self):
        response = self.client.get(reverse('product_list'))
        self.assertIn('Content-Security-Policy', response)
        self.assertIn("object-src 'none'", response['Content-Security-Policy'])
        self.assertEqual(
            response['Permissions-Policy'],
            'camera=(), microphone=(), geolocation=(), payment=(), usb=()',
        )
        self.assertEqual(response['X-Frame-Options'], 'DENY')
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(
            response['X-Permitted-Cross-Domain-Policies'], 'none'
        )
        self.assertIn(
            'https://res.cloudinary.com',
            response['Content-Security-Policy'],
        )

    def test_admin_pages_are_noindex_and_not_cached(self):
        for url in (reverse('admin_login'), '/admin/login/'):
            response = Client().get(url)
            self.assertEqual(
                response['X-Robots-Tag'], 'noindex, nofollow, noarchive'
            )
            self.assertEqual(response['Cache-Control'], 'no-store, private')

    def test_checkout_uses_fresh_stock_after_cart_was_read(self):
        User.objects.create_user('freshbuyer', password='testpass123')
        self.client.login(username='freshbuyer', password='testpass123')
        self.client.post(reverse('add_to_cart', args=['glass-pipe']), {'quantity': 2})
        Product.objects.filter(pk=self.product.pk).update(stock=10)

        response = self.client.post(reverse('checkout'), {
            'customer_name': 'Fresh Buyer',
            'shipping_address': '2 Test Street',
        })
        self.assertEqual(response.status_code, 302)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 8)

    def test_cart_tolerates_tampered_session(self):
        session = self.client.session
        session['cart'] = {'not-a-number': 5, str(self.product.pk): 2}
        session.save()
        response = self.client.get(reverse('cart'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['items']), 1)
        self.assertEqual(response.context['items'][0]['quantity'], 2)

    def test_cart_quantity_can_be_changed_and_item_removed(self):
        self.client.post(reverse('add_to_cart', args=['glass-pipe']), {'quantity': 2})
        url = reverse('update_cart', args=[self.product.pk])

        response = self.client.post(url, {'delta': 1})
        self.assertRedirects(response, reverse('cart'))
        self.assertEqual(self.client.session['cart'][str(self.product.pk)], 3)

        response = self.client.post(url, {'quantity': '0'}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['quantity'], 0)
        self.assertNotIn(str(self.product.pk), self.client.session['cart'])

    def test_update_cart_clamps_to_stock(self):
        self.client.post(reverse('add_to_cart', args=['glass-pipe']), {'quantity': 2})
        url = reverse('update_cart', args=[self.product.pk])

        self.client.post(url, {'quantity': 999})
        self.assertEqual(self.client.session['cart'][str(self.product.pk)], self.product.stock)

        self.client.post(url, {'delta': -999})
        self.assertNotIn(str(self.product.pk), self.client.session['cart'])

    def test_profile_rejects_non_image_picture(self):
        User.objects.create_user('uploader', password='testpass123')
        self.client.login(username='uploader', password='testpass123')
        upload = SimpleUploadedFile(
            'notes.txt', b'definitely not an image', content_type='text/plain'
        )
        response = self.client.post(reverse('profile'), {
            'first_name': 'Upload',
            'last_name': 'Tester',
            'email': 'uploader@example.com',
            'phone': '+254700000002',
            'address': 'Kilimani, Nairobi',
            'picture': upload,
        })
        self.assertEqual(response.status_code, 200)
        form = response.context['profile_form']
        self.assertIn(
            'Please choose a JPG, PNG, WebP or GIF image.',
            form.errors['picture'],
        )

    def test_profile_rejects_fake_image_extension(self):
        User.objects.create_user('fakeuploader', password='testpass123')
        self.client.login(username='fakeuploader', password='testpass123')
        upload = SimpleUploadedFile(
            'fake.png', b'not really a png', content_type='image/png'
        )
        response = self.client.post(reverse('profile'), {
            'first_name': 'Fake',
            'last_name': 'Uploader',
            'email': 'fakeuploader@example.com',
            'phone': '+254700000003',
            'address': 'Westlands, Nairobi',
            'picture': upload,
        })
        self.assertEqual(response.status_code, 200)
        form = response.context['profile_form']
        self.assertIn(
            'That file does not look like a supported image.',
            form.errors['picture'],
        )

    def test_profile_shows_clean_error_when_cloudinary_is_placeholder(self):
        import os

        from django.conf import settings

        User.objects.create_user('placeholderuploader', password='testpass123')
        self.client.login(username='placeholderuploader', password='testpass123')
        upload = SimpleUploadedFile(
            'photo.png',
            b'\x89PNG\r\n\x1a\n' + b'\x00' * 16,
            content_type='image/png',
        )
        storages = {
            **settings.STORAGES,
            'default': {'BACKEND': 'store.storage.CloudinaryMediaStorage'},
        }
        with override_settings(STORAGES=storages), patch.dict(
            os.environ,
            {'CLOUDINARY_URL': 'cloudinary://<your_api_key>:<your_api_secret>@demo'},
        ):
            response = self.client.post(reverse('profile'), {
                'first_name': 'Placeholder',
                'last_name': 'Uploader',
                'email': 'placeholder@example.com',
                'phone': '+254700000004',
                'address': 'Kilimani, Nairobi',
                'picture': upload,
            })
        self.assertEqual(response.status_code, 200)
        form = response.context['profile_form']
        self.assertTrue(
            any(
                'Photo uploads are not switched on yet.' in error
                for error in form.errors['picture']
            )
        )

    def test_pages_include_csrf_meta_token(self):
        response = self.client.get(reverse('product_list'))
        self.assertContains(response, 'name="csrf-token"')

    def test_information_and_policy_pages_are_public(self):
        for name in (
            'about', 'contact', 'delivery', 'faq',
            'terms', 'privacy', 'returns', 'age_policy',
        ):
            with self.subTest(page=name):
                response = Client().get(reverse(name))
                self.assertEqual(response.status_code, 200)

    def test_footer_and_shop_link_to_trust_pages(self):
        response = self.client.get(reverse('product_list'))
        for name in ('about', 'contact', 'delivery', 'faq', 'privacy', 'returns', 'age_policy'):
            self.assertContains(response, reverse(name))
        self.assertContains(response, 'Real feedback only')
        self.assertNotContains(response, 'Sample reviews')
        self.assertNotContains(response, 'not verified customer reviews')

    def test_order_timeline_reflects_status(self):
        user = User.objects.create_user('timeline', password='testpass123')
        order = Order.objects.create(
            user=user,
            total=Decimal('10.00'),
            customer_name='Timeline Tester',
            shipping_address='1 Test Street',
        )

        self.assertEqual(
            [step['state'] for step in order.status_timeline()],
            ['done', 'current', 'todo'],
        )

        order.status = Order.Status.PAID
        self.assertEqual(
            [step['state'] for step in order.status_timeline()],
            ['done', 'done', 'current'],
        )

        order.status = Order.Status.FULFILLED
        self.assertEqual(
            [step['state'] for step in order.status_timeline()],
            ['done', 'done', 'done'],
        )

        order.status = Order.Status.CANCELLED
        self.assertEqual(order.status_timeline(), [])

    def test_order_detail_shows_progress_and_confirmed_label(self):
        user = User.objects.create_user('tracker', password='testpass123')
        order = Order.objects.create(
            user=user,
            total=Decimal('10.00'),
            customer_name='Tracker',
            shipping_address='1 Test Street',
            status=Order.Status.PAID,
        )
        self.client.login(username='tracker', password='testpass123')
        response = self.client.get(reverse('order_detail', args=[order.pk]))
        self.assertContains(response, 'Order progress')
        self.assertContains(response, 'Confirmed on WhatsApp')
        self.assertContains(response, 'Confirmed')
        self.assertNotContains(response, '>Paid<')

    def test_robots_txt_allows_public_pages_and_points_to_sitemap(self):
        response = Client().get('/robots.txt')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response['Content-Type'], 'text/plain; charset=utf-8'
        )
        body = response.content.decode()
        self.assertIn('User-agent: *', body)
        self.assertIn('Allow: /', body)
        self.assertIn('Disallow: /admin/', body)
        self.assertIn('Disallow: /cart/', body)
        self.assertIn(
            'Sitemap: http://testserver/sitemap.xml', body
        )

    def test_sitemap_lists_public_pages_and_active_products(self):
        inactive = Product.objects.create(
            category=self.product.category,
            name='Hidden Item',
            slug='hidden-item',
            price=Decimal('5.00'),
            stock=1,
            is_active=False,
        )
        response = Client().get('/sitemap.xml')
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn('http://testserver/', body)
        self.assertIn('http://testserver/about/', body)
        self.assertIn(
            f'http://testserver{self.product.get_absolute_url()}', body
        )
        self.assertNotIn(inactive.slug, body)
        self.assertNotIn('/cart/', body)
        self.assertNotIn('/checkout/', body)
        self.assertNotIn('/admin/', body)
        self.assertNotIn('/profile/', body)

    def test_product_list_has_description_canonical_and_local_business_schema(self):
        response = self.client.get(reverse('product_list'))
        self.assertContains(response, '<meta name="description" content="')
        self.assertContains(
            response,
            '<link rel="canonical" href="http://testserver/">',
        )
        self.assertContains(response, '<meta property="og:title" content="')
        self.assertContains(response, 'application/ld+json')
        self.assertContains(response, '"@type":"LocalBusiness"')
        self.assertContains(response, '"addressLocality":"Nairobi"')
        self.assertContains(response, '"addressCountry":"KE"')
        self.assertContains(response, '"areaServed":{"@type":"City","name":"Nairobi"}')
        self.assertNotContains(response, 'streetAddress')

    def test_product_detail_has_product_schema_offer_and_og_image(self):
        response = self.client.get(self.product.get_absolute_url())
        self.assertContains(response, '"@type":"Product"')
        self.assertContains(response, '"priceCurrency":"KES"')
        self.assertContains(response, '"price":"10.00"')
        self.assertContains(response, 'https://schema.org/InStock')
        self.assertContains(response, '<meta property="og:type" content="product">')
        self.assertContains(response, 'property="og:image"')
        self.assertContains(
            response,
            f'<link rel="canonical" href="http://testserver{self.product.get_absolute_url()}">',
        )

    def test_product_schema_escapes_script_tags_in_description(self):
        self.product.description = 'Nice pipe </script><script>alert(1)</script>'
        self.product.save()
        response = self.client.get(self.product.get_absolute_url())
        self.assertNotIn('</script><script>alert(1)', response.content.decode())
        self.assertIn('\\u003c/script\\u003e', response.content.decode())

    def test_private_and_search_pages_are_noindex(self):
        self.client.post(reverse('age_gate'), {'confirm_age': 'yes'})
        for url in (reverse('cart'), reverse('login'), reverse('register')):
            response = self.client.get(url)
            self.assertContains(response, '<meta name="robots" content="noindex')
        response = self.client.get(reverse('product_list') + '?q=glass')
        self.assertContains(
            response, '<meta name="robots" content="noindex, follow">'
        )

    def test_search_crawler_can_read_products_without_age_gate(self):
        crawler = Client(HTTP_USER_AGENT=(
            'Mozilla/5.0 (compatible; Googlebot/2.1; '
            '+http://www.google.com/bot.html)'
        ))
        response = crawler.get(reverse('product_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Glass Pipe')
        detail = crawler.get(self.product.get_absolute_url())
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, 'Glass Pipe')
        # Non-Googlebot POSTs still need the age gate session.
        post = crawler.post(
            reverse('add_to_cart', args=[self.product.slug]), {'quantity': 1}
        )
        self.assertEqual(post.status_code, 302)
        self.assertTrue(post['Location'].startswith(reverse('age_gate')))

    def test_robots_and_sitemap_are_public_without_age_gate(self):
        for url in ('/robots.txt', '/sitemap.xml'):
            response = Client().get(url)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn('age-check', response.get('Location', ''))

    def test_checkout_shows_progress_steps_from_bag_to_whatsapp(self):
        User.objects.create_user('stepper', password='testpass123')
        self.client.login(username='stepper', password='testpass123')
        self.client.post(
            reverse('add_to_cart', args=[self.product.slug]), {'quantity': 1}
        )

        cart = self.client.get(reverse('cart'))
        self.assertContains(cart, 'checkout-steps')
        self.assertContains(cart, 'aria-current="step"')
        self.assertContains(cart, 'cs-label">Bag<', html=False)

        details = self.client.get(reverse('checkout'))
        self.assertContains(details, 'checkout-steps')
        self.assertContains(details, 'cs-label">Your details<', html=False)

        response = self.client.post(reverse('checkout'), {
            'customer_name': 'Step Tester',
            'shipping_address': 'Nairobi',
        })
        order = Order.objects.get()
        self.assertRedirects(
            response, reverse('whatsapp_checkout', args=[order.pk])
        )
        final = self.client.get(
            reverse('whatsapp_checkout', args=[order.pk])
        )
        self.assertContains(final, 'checkout-steps')
        self.assertContains(final, 'cs-label">WhatsApp<', html=False)

    def test_sold_out_product_explains_disabled_button_and_offers_whatsapp(self):
        self.product.stock = 0
        self.product.save()

        listing = self.client.get(reverse('product_list'))
        self.assertContains(listing, 'aria-label="Glass Pipe is sold out"')
        self.assertContains(listing, 'title="Sold out — message us on WhatsApp to ask about restocks"')
        self.assertContains(listing, 'Sold out')

        detail = self.client.get(self.product.get_absolute_url())
        self.assertContains(detail, "Ask when it's back")
        self.assertContains(detail, 'wa.me')

    def test_form_errors_explain_how_to_fix_them(self):
        register = self.client.post(reverse('register'), {
            'username': 'newcustomer',
            'email': '',
            'password1': 'Cloud9Strong!2026',
            'password2': 'DifferentPass!2026',
        })
        self.assertEqual(register.status_code, 200)
        self.assertContains(register, 'Please fix the highlighted fields')
        self.assertContains(register, 'The two passwords do not match')
        self.assertContains(
            register,
            'Please confirm that you are 21 or older to create an account.',
        )

        User.objects.create_user('logincheck', password='testpass123')
        login = self.client.post(reverse('login'), {
            'username': 'logincheck',
            'password': 'wrong-password',
        })
        self.assertContains(login, 'That username and password do not match')

    def test_listing_empty_state_can_clear_search_and_filters(self):
        response = self.client.get(reverse('product_list'))
        self.assertContains(response, 'id="clearFilters"')
        self.assertContains(response, 'id="savedChip" aria-pressed="false"', html=False)
        self.assertContains(response, 'Clear search &amp; filters', html=False)
        self.assertContains(response, 'No matches here.')

    def test_category_pages_have_unique_seo_and_legacy_urls_redirect(self):
        empty = Category.objects.create(
            name='Apparel', slug='apparel', description='Shop merch.',
        )
        self.product.category.description = 'Glass and ceramic pieces.'
        self.product.category.save()

        page = self.client.get(reverse('category', args=['glass']))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, '<title>Glass in Nairobi | CLOUD9 KENYA</title>')
        self.assertContains(
            page,
            '<link rel="canonical" href="http://testserver/category/glass/">',
        )
        self.assertContains(page, '<meta name="robots" content="index, follow">')
        self.assertContains(page, 'Glass and ceramic pieces.')

        empty_page = self.client.get(reverse('category', args=[empty.slug]))
        self.assertEqual(empty_page.status_code, 200)
        self.assertContains(
            empty_page, '<meta name="robots" content="noindex, follow">'
        )
        self.assertNotContains(empty_page, 'Glass Pipe')

        home = self.client.get(reverse('product_list'))
        self.assertContains(home, 'href="/category/glass/"')
        self.assertNotContains(home, 'href="/category/apparel/"')

        legacy = self.client.get(reverse('product_list') + '?category=glass')
        self.assertEqual(legacy.status_code, 301)
        self.assertEqual(legacy['Location'], '/category/glass/')

        legacy_query = self.client.get(
            reverse('product_list') + '?category=glass&q=pipe'
        )
        self.assertEqual(legacy_query.status_code, 301)
        self.assertEqual(legacy_query['Location'], '/category/glass/?q=pipe')

    def test_sitemap_lists_categories_with_products_and_product_images(self):
        Category.objects.create(
            name='Apparel', slug='apparel', description='Shop merch.',
        )
        self.product.image = 'store/products/glass_pipe/hero.webp'
        self.product.gallery = [
            'store/products/glass_pipe/side.webp',
        ]
        self.product.save()

        response = Client().get('/sitemap.xml')
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn('http://testserver/category/glass/', body)
        self.assertNotIn('/category/apparel/', body)
        self.assertIn('xmlns:image="http://www.google.com/schemas/sitemap-image/1.1"', body)
        self.assertIn(
            '<image:loc>http://testserver/static/store/products/glass_pipe/hero.webp</image:loc>',
            body,
        )
        self.assertIn(
            '<image:loc>http://testserver/static/store/products/glass_pipe/side.webp</image:loc>',
            body,
        )

    # --- Performance regression tests ---

    def test_public_categories_are_cached_and_invalidated(self):
        cache.clear()
        with CaptureQueriesContext(connection) as queries:
            first = get_public_categories()
            second = get_public_categories()
        self.assertEqual(len(queries), 1)
        self.assertIn('glass', [c.slug for c in first])
        self.assertEqual(
            [c.pk for c in first], [c.pk for c in second]
        )

        empty = Category.objects.create(
            name='Cache Test Empty', slug='cache-test-empty'
        )
        self.assertNotIn(
            'cache-test-empty', [c.slug for c in get_public_categories()]
        )

        extra = Product.objects.create(
            category=empty,
            name='Extra Item',
            slug='extra-item',
            price=Decimal('5.00'),
            stock=2,
        )
        self.assertIn(
            'cache-test-empty', [c.slug for c in get_public_categories()]
        )

        extra.is_active = False
        extra.save()
        self.assertNotIn(
            'cache-test-empty', [c.slug for c in get_public_categories()]
        )

        extra.is_active = True
        extra.save()
        self.assertIn(
            'cache-test-empty', [c.slug for c in get_public_categories()]
        )

        self.product.category.name = 'Glassware'
        self.product.category.save()
        self.assertIn(
            'Glassware', [c.name for c in get_public_categories()]
        )

        extra.delete()
        self.assertNotIn(
            'cache-test-empty', [c.slug for c in get_public_categories()]
        )

    def test_performance_indexes_exist_in_database(self):
        expected = {
            Product._meta.db_table: {
                'product_active_name_idx',
                'product_cat_active_name_idx',
                'product_active_stock_idx',
            },
            Order._meta.db_table: {
                'order_user_created_idx',
                'order_status_created_idx',
                'order_created_idx',
            },
            AccountDeletionRequest._meta.db_table: {
                'deletion_status_created_idx',
                'deletion_created_idx',
            },
        }
        with connection.cursor() as cursor:
            for table, names in expected.items():
                constraints = connection.introspection.get_constraints(
                    cursor, table
                )
                for name in names:
                    self.assertIn(name, constraints, f'{name} missing on {table}')

    def test_product_list_query_count_stays_flat_as_catalog_grows(self):
        self.client.get(reverse('product_list'))
        with CaptureQueriesContext(connection) as baseline:
            response = self.client.get(reverse('product_list'))
        self.assertEqual(response.status_code, 200)
        baseline_products = len(response.context['products'])

        extra_category = Category.objects.create(
            name='Perf Accessories', slug='perf-accessories'
        )
        for index in range(6):
            Product.objects.create(
                category=extra_category,
                name=f'Extra {index}',
                slug=f'extra-{index}',
                price=Decimal('5.00'),
                stock=2,
            )
        # One request rebuilds the invalidated category cache.
        self.client.get(reverse('product_list'))
        with CaptureQueriesContext(connection) as after:
            response = self.client.get(reverse('product_list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(after), len(baseline))
        self.assertEqual(
            len(response.context['products']), baseline_products + 6
        )

    def test_product_detail_query_count_stays_flat_with_related_items(self):
        for index in range(4):
            Product.objects.create(
                category=self.product.category,
                name=f'Related {index}',
                slug=f'related-{index}',
                price=Decimal('5.00'),
                stock=2,
            )
        with CaptureQueriesContext(connection) as baseline:
            response = self.client.get(self.product.get_absolute_url())
        self.assertEqual(response.status_code, 200)

        for index in range(4, 10):
            Product.objects.create(
                category=self.product.category,
                name=f'Related {index}',
                slug=f'related-{index}',
                price=Decimal('5.00'),
                stock=2,
            )
        with CaptureQueriesContext(connection) as after:
            response = self.client.get(self.product.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(after), len(baseline))
        self.assertEqual(len(response.context['related_products']), 4)

    def test_order_pages_query_count_stays_flat_with_items(self):
        buyer = User.objects.create_user('querybuyer', password='testpass123')
        self.client.login(username='querybuyer', password='testpass123')
        order = Order.objects.create(
            user=buyer,
            total=Decimal('10.00'),
            customer_name='Query Buyer',
            shipping_address='1 Test Street',
        )
        OrderItem.objects.create(
            order=order,
            product=self.product,
            name=self.product.name,
            price=self.product.price,
            quantity=1,
        )
        urls = [
            reverse('order_detail', args=[order.pk]),
            reverse('whatsapp_checkout', args=[order.pk]),
        ]
        with CaptureQueriesContext(connection) as baseline:
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 200)
        baseline_count = len(baseline)

        OrderItem.objects.bulk_create([
            OrderItem(
                order=order,
                product=self.product,
                name=self.product.name,
                price=self.product.price,
                quantity=1,
            )
            for _ in range(5)
        ])
        with CaptureQueriesContext(connection) as after:
            for url in urls:
                self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(len(after), baseline_count)

    def test_admin_dashboard_query_count_stays_flat_with_more_data(self):
        staff = User.objects.create_user(
            'queryadmin', password='testpass123', is_staff=True
        )
        customer = User.objects.create_user(
            'querycustomer', password='testpass123'
        )
        # Seed one order first so the fixed prefetch-items query is included
        # in the baseline as well.
        first_order = Order.objects.create(
            user=customer,
            total=Decimal('10.00'),
            customer_name='First Customer',
            shipping_address='1 Test Street',
        )
        OrderItem.objects.create(
            order=first_order,
            product=self.product,
            name=self.product.name,
            price=self.product.price,
            quantity=1,
        )
        self.client.login(username='queryadmin', password='testpass123')
        with CaptureQueriesContext(connection) as baseline:
            response = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(response.status_code, 200)

        for index in range(5):
            order = Order.objects.create(
                user=customer,
                total=Decimal('20.00'),
                customer_name=f'Customer {index}',
                shipping_address='1 Test Street',
                status=Order.Status.PAID if index % 2 else Order.Status.PENDING,
            )
            OrderItem.objects.create(
                order=order,
                product=self.product,
                name=self.product.name,
                price=self.product.price,
                quantity=2,
            )
        AccountDeletionRequest.objects.create(
            user=customer,
            username=customer.username,
            email='customer@example.com',
        )
        AccountDeletionRequest.objects.create(
            user=customer,
            username='old-customer',
            status=AccountDeletionRequest.Status.REJECTED,
            reviewed_by=staff,
        )
        category = Category.objects.create(
            name='Admin Extra', slug='admin-extra'
        )
        Product.objects.create(
            category=category,
            name='Low Stock Item',
            slug='low-stock-item',
            price=Decimal('5.00'),
            stock=2,
        )
        with CaptureQueriesContext(connection) as after:
            response = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(after), len(baseline))
        self.assertEqual(response.context['stats']['orders'], 6)
        self.assertEqual(response.context['chart'][-1]['count'], 6)
        self.assertEqual(response.context['stats']['deletion_requests'], 1)

    def test_image_loading_and_hero_priority_attributes(self):
        self.product.image = 'store/products/glass_pipe/hero.webp'
        self.product.gallery = [
            'store/products/glass_pipe/hero.webp',
            'store/products/glass_pipe/side.webp',
        ]
        self.product.save()

        listing = self.client.get(reverse('product_list'))
        self.assertContains(listing, 'loading="lazy" decoding="async"')
        self.assertContains(
            listing,
            '<img class="footer-logo"',
        )
        self.assertContains(
            listing,
            'class="footer-logo" src="/static/store/brand/cloud9-logo.webp" alt="" width="96" height="45" loading="lazy" decoding="async"',
        )

        detail = self.client.get(self.product.get_absolute_url())
        self.assertContains(
            detail, 'data-hero-image fetchpriority="high" decoding="async"'
        )
        self.assertContains(detail, 'alt="" loading="lazy" decoding="async"')

        self.client.post(
            reverse('add_to_cart', args=[self.product.slug]), {'quantity': 1}
        )
        cart = self.client.get(reverse('cart'))
        self.assertContains(
            cart,
            'class="table-thumb" src="/static/store/products/glass_pipe/hero.webp" alt="Glass Pipe" loading="lazy" decoding="async"',
        )
        panel = self.client.get(reverse('cart_panel'))
        self.assertContains(
            panel,
            'data-quantity="1" data-stock="3" data-unit-price="10" data-line-total="10"',
        )
        self.assertContains(
            panel,
            'src="/static/store/products/glass_pipe/hero.webp" alt="Glass Pipe" loading="lazy" decoding="async"',
        )

        staff = User.objects.create_user(
            'imageadmin', password='testpass123', is_staff=True
        )
        self.client.login(username='imageadmin', password='testpass123')
        admin_page = self.client.get(reverse('admin_dashboard'))
        self.assertContains(admin_page, 'loading="lazy" decoding="async"')

    def test_optimistic_ui_scripts_include_rollback_and_reconciliation(self):
        static_dir = pathlib.Path(__file__).resolve().parent / 'static' / 'store'
        app_js = (static_dir / 'app.js').read_text()
        admin_js = (static_dir / 'admin.js').read_text()
        for marker in (
            'adjustBadges',
            'setDrawerItemQuantity',
            'restoreDrawerItem',
            'setCartRowQuantity',
            'refreshCartPanel',
        ):
            self.assertIn(marker, app_js)
        for marker in ('paint(next)', 'paint(current)', 'optimisticActive'):
            self.assertIn(marker, admin_js)


class StorageTests(SimpleTestCase):
    def test_cloudinary_url_is_cleaned_from_dashboard_copy_paste(self):
        from .storage import _clean_cloudinary_url, _parse_cloudinary_url

        variants = [
            'cloudinary://key:secret@demo',
            'CLOUDINARY_URL=cloudinary://key:secret@demo',
            'CLOUDINARY_URL="cloudinary://key:secret@demo"',
            "export CLOUDINARY_URL='cloudinary://key:secret@demo'",
            '  cloudinary://key:secret@demo  ',
        ]
        for raw in variants:
            with self.subTest(raw=raw):
                self.assertEqual(
                    _clean_cloudinary_url(raw),
                    'cloudinary://key:secret@demo',
                )
                parsed = _parse_cloudinary_url(raw)
                self.assertEqual(parsed.scheme, 'cloudinary')
                self.assertEqual(parsed.hostname, 'demo')
                self.assertEqual(parsed.username, 'key')
                self.assertEqual(parsed.password, 'secret')

    def test_cloudinary_placeholders_are_not_treated_as_configured(self):
        from .storage import cloudinary_uploads_configured

        self.assertFalse(
            cloudinary_uploads_configured(
                'cloudinary://<your_api_key>:<your_api_secret>@demo'
            )
        )
        self.assertFalse(
            cloudinary_uploads_configured(
                'cloudinary://your_api_key:your_api_secret@demo'
            )
        )
        self.assertFalse(cloudinary_uploads_configured(''))
        self.assertTrue(
            cloudinary_uploads_configured('cloudinary://key:secret@demo')
        )

    def test_storage_cleans_env_before_cloudinary_auto_loads_it(self):
        import os

        from .storage import CloudinaryMediaStorage

        previous = os.environ.get('CLOUDINARY_URL')
        try:
            os.environ['CLOUDINARY_URL'] = (
                'CLOUDINARY_URL=cloudinary://key:secret@demo'
            )
            CloudinaryMediaStorage()._configure()
            self.assertEqual(
                os.environ['CLOUDINARY_URL'],
                'cloudinary://key:secret@demo',
            )
        finally:
            if previous is None:
                os.environ.pop('CLOUDINARY_URL', None)
            else:
                os.environ['CLOUDINARY_URL'] = previous

