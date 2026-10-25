"""Account invitation and notification helpers used by the public views."""

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.urls import reverse
from django.utils import timezone

from .models import AccountSetup


class ExistingAccountError(ValueError):
    """Raised when an invitation must not take over an existing or pending account."""


def create_pending_user(email, first_name="", last_name=""):
    """Create an inactive account with no usable password until email setup completes."""
    User = get_user_model()
    user = User(
        username=f"setup_{secrets.token_hex(16)}",
        email=email,
        first_name=first_name,
        last_name=last_name,
        is_active=False,
    )
    user.set_unusable_password()
    user.save()
    return user


def prepare_account_invitation(
    email,
    role,
    *,
    requested_by,
    station=None,
    site=None,
    first_name="",
    last_name="",
    allow_pending_resend=False,
):
    """Create or safely reissue a pending account setup link for a chosen role."""
    User = get_user_model()
    user = User.objects.filter(email__iexact=email).first()
    is_pending_setup_account = bool(
        user
        and not user.is_active
        and not user.has_usable_password()
        and user.username.startswith("setup_")
    )
    if user and (not is_pending_setup_account or not allow_pending_resend):
        raise ExistingAccountError("An account already uses that email address.")
    if user is None:
        user = create_pending_user(email)

    user.first_name = first_name
    user.last_name = last_name
    user.save(update_fields=["first_name", "last_name"])
    setup, raw_token = issue_account_setup(
        user,
        role,
        requested_by=requested_by,
        station=station,
        site=site,
        first_name=first_name,
        last_name=last_name,
    )
    return user, setup, raw_token


def issue_account_setup(user, role, *, requested_by=None, station=None, site=None, **profile_data):
    """Invalidate older links and create a fresh one-time setup token."""
    now = timezone.now()
    AccountSetup.objects.filter(
        user=user, accepted_at__isnull=True, expires_at__gt=now,
    ).update(expires_at=now)

    raw_token = secrets.token_urlsafe(32)
    ttl_hours = max(1, settings.ACCOUNT_SETUP_TTL_HOURS)
    setup = AccountSetup.objects.create(
        user=user,
        role=role,
        token_hash=hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
        requested_by=requested_by,
        station=station,
        site=site,
        expires_at=now + timedelta(hours=ttl_hours),
        **profile_data,
    )
    return setup, raw_token


def send_account_setup_email(request, user, role, raw_token):
    """Send an expiring setup link; only the token hash is retained in the database."""
    setup_url = request.build_absolute_uri(
        reverse("dashboards:complete_account_setup", kwargs={"token": raw_token})
    )
    body = (
        f"An account has been prepared for you on Firefighter Safety Net with the role: {role}.\n\n"
        "Use the one-time link below to choose your username and password and finish setting up your account.\n"
        f"{setup_url}\n\n"
        f"This link expires in {max(1, settings.ACCOUNT_SETUP_TTL_HOURS)} hours. "
        "If you did not expect this email, you can ignore it."
    )
    return send_mail(
        subject="Complete your Firefighter Safety Net account setup",
        message=body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=False,
    )


def send_role_change_email(user, role):
    """Notify an active user after an administrator changes their dashboard role."""
    if not user.email:
        return 0
    return send_mail(
        subject="Your Firefighter Safety Net role was updated",
        message=(
            f"Hello {user.get_full_name() or user.get_username()},\n\n"
            f"A platform administrator assigned your account the role: {role}.\n"
            "Sign in with your existing account to open the dashboard.\n"
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=False,
    )


def account_setup_token_hash(raw_token):
    """Return the database lookup digest for an emailed setup token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
