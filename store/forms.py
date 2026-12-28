from pathlib import Path

from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from .models import Profile
from .security import (
    clear_login_failures,
    lockout_message,
    record_login_failure,
)

MAX_PICTURE_BYTES = 2 * 1024 * 1024
PICTURE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.gif'}


def _is_image_signature(picture):
    """Check common image magic bytes without adding a Pillow dependency."""
    picture.seek(0)
    head = picture.read(12)
    picture.seek(0)
    return (
        head.startswith(b'\x89PNG\r\n\x1a\n')
        or head.startswith(b'\xff\xd8\xff')
        or head.startswith((b'GIF87a', b'GIF89a'))
        or (head[:4] == b'RIFF' and head[8:12] == b'WEBP')
    )


class LoginThrottleMixin:
    """Block sign-in after repeated failures and count each failed attempt."""

    def __init__(self, request=None, *args, **kwargs):
        # Pass the request positionally: AuthenticationForm's signature is
        # (request=None, *args, **kwargs), so form data in args must follow it.
        super().__init__(request, *args, **kwargs)
        self.fields['username'].widget.attrs.update({
            'autocomplete': 'username',
            'autocapitalize': 'none',
            'spellcheck': 'false',
        })
        self.fields['username'].error_messages['required'] = 'Enter your username.'
        self.fields['password'].widget.attrs.update({
            'autocomplete': 'current-password',
        })
        self.fields['password'].error_messages['required'] = 'Enter your password.'

    def clean(self):
        username = (
            self.cleaned_data.get('username')
            or self.data.get('username')
            or ''
        )
        blocked = lockout_message(self.request, username)
        if blocked:
            raise ValidationError(blocked, code='login_locked')

        try:
            cleaned = super().clean()
        except ValidationError:
            record_login_failure(self.request, username)
            blocked = lockout_message(self.request, username)
            if blocked:
                raise ValidationError(blocked, code='login_locked') from None
            raise

        clear_login_failures(self.request, username)
        return cleaned


class ThrottledAuthenticationForm(LoginThrottleMixin, AuthenticationForm):
    """Customer sign-in with lockout protection."""

    error_messages = {
        **AuthenticationForm.error_messages,
        'invalid_login': (
            'That username and password do not match. Check them for '
            'typos and try again.'
        ),
    }


class ThrottledAdminAuthenticationForm(
    LoginThrottleMixin, AdminAuthenticationForm
):
    """Django admin sign-in with lockout protection and staff checks."""


class RegisterForm(UserCreationForm):
    email = forms.EmailField(required=False)
    confirm_age = forms.BooleanField(
        required=True,
        label='I confirm I am 21 or older',
        error_messages={
            'required': (
                'Please confirm that you are 21 or older to create an account.'
            ),
        },
    )
    error_messages = {
        **UserCreationForm.error_messages,
        'password_mismatch': (
            'The two passwords do not match. Enter the same password in '
            'both fields.'
        ),
    }

    class Meta:
        model = User
        fields = ('username', 'email', 'password1', 'password2')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].error_messages.update({
            'required': 'Choose a username.',
            'unique': 'That username is already taken. Choose another one.',
        })
        self.fields['password1'].error_messages['required'] = (
            'Choose a password.'
        )
        self.fields['password2'].error_messages['required'] = (
            'Enter the same password again to confirm it.'
        )

    def clean_username(self):
        username = (self.cleaned_data.get('username') or '').strip()
        if username.lower() == 'deleted-account':
            raise ValidationError(
                'That username is reserved. Choose another one.'
            )
        return username


class UserDetailsForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ('first_name', 'last_name', 'email')
        widgets = {
            'email': forms.EmailInput(attrs={'type': 'email', 'autocomplete': 'email'}),
        }

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip()
        if email and User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise ValidationError('That email address is already in use.')
        return email


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ('phone', 'address', 'picture')
        widgets = {
            'phone': forms.TextInput(attrs={
                'type': 'tel', 'placeholder': '+254 700 000 000'
            }),
            'address': forms.Textarea(attrs={
                'rows': 3, 'placeholder': 'Estate, street, building or pickup point'
            }),
        }
        labels = {
            'phone': 'Phone number',
            'address': 'Address / pickup point',
            'picture': 'Profile picture',
        }

    def clean_picture(self):
        picture = self.cleaned_data.get('picture')
        if not picture:
            return picture
        if Path(picture.name).suffix.lower() not in PICTURE_EXTENSIONS:
            raise ValidationError('Please choose a JPG, PNG, WebP or GIF image.')
        if picture.size > MAX_PICTURE_BYTES:
            raise ValidationError('Profile pictures must be 2 MB or smaller.')
        content_type = getattr(picture, 'content_type', '') or ''
        if content_type and not content_type.startswith('image/'):
            raise ValidationError('That file does not look like an image.')
        if not _is_image_signature(picture):
            raise ValidationError('That file does not look like a supported image.')
        from django.conf import settings
        from .storage import cloudinary_uploads_configured

        if (
            settings.STORAGES.get('default', {}).get('BACKEND')
            == 'store.storage.CloudinaryMediaStorage'
            and not cloudinary_uploads_configured()
        ):
            raise ValidationError(
                'Photo uploads are not switched on yet. Please try again later '
                'or message us on WhatsApp.'
            )
        return picture


class DeleteAccountForm(forms.Form):
    password = forms.CharField(
        label='Current password',
        widget=forms.PasswordInput(attrs={'autocomplete': 'current-password'}),
        error_messages={
            'required': 'Enter your current password to confirm this request.',
        },
    )
    reason = forms.CharField(
        required=False,
        max_length=500,
        label='Reason (optional)',
        widget=forms.Textarea(attrs={
            'rows': 2,
            'placeholder': 'Tell us why you are leaving, if you would like to.',
        }),
    )
    confirm = forms.BooleanField(
        required=True,
        label='I understand this will be sent to an admin for approval.',
        error_messages={
            'required': (
                'Tick the box to confirm an admin will review your request.'
            ),
        },
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_password(self):
        password = self.cleaned_data.get('password') or ''
        if not self.user.check_password(password):
            raise ValidationError(
                'That password is not correct. Enter your current account '
                'password.'
            )
        return password


class CheckoutForm(forms.Form):
    customer_name = forms.CharField(
        max_length=120,
        label='Full name',
        error_messages={
            'required': 'Enter the name we should use for this order.',
        },
    )
    shipping_address = forms.CharField(
        max_length=500,
        widget=forms.Textarea(attrs={'rows': 3}),
        label='Contact / pickup address',
        error_messages={
            'required': (
                'Add a delivery address or pickup point so we can arrange '
                'your order.'
            ),
        },
    )
    notes = forms.CharField(
        required=False,
        max_length=1000,
        widget=forms.Textarea(attrs={'rows': 2}),
        label='Notes (optional)',
    )
