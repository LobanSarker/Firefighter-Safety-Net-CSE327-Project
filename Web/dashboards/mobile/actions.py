"""Create, check and remove the sign-in tokens of the mobile app.

A token is a long random string handed to the app once, at sign-in. The database keeps
only its SHA-256 hash. A token is valid for TOKEN_LIFETIME after it was last used, so a
phone that is used every day stays signed in, and a lost phone stops working on its own.
"""
import hashlib
import secrets
from datetime import timedelta

from django.utils import timezone

from ..models import ApiToken

TOKEN_LIFETIME = timedelta(days=30)

# last_used_at / expires_at are saved at most this often, so the app's polling
# (every few seconds) does not write to the database on every request.
TOUCH_INTERVAL = timedelta(minutes=5)

# Longest token text we bother looking up (ours are 43 characters).
MAX_TOKEN_LENGTH = 200


def hash_token(raw):
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def issue_token(user, device=""):
    """Create a new token for `user` and return the raw text (it is never stored)."""
    now = timezone.now()
    ApiToken.objects.filter(user=user, expires_at__lte=now).delete()  # tidy up old ones
    raw = secrets.token_urlsafe(32)
    ApiToken.objects.create(
        user=user, key_hash=hash_token(raw), device=(device or "")[:120],
        last_used_at=now, expires_at=now + TOKEN_LIFETIME,
    )
    return raw


def user_for_token(raw):
    """The active user a token belongs to, or None when it is unknown, expired or disabled."""
    if not raw or len(raw) > MAX_TOKEN_LENGTH:
        return None
    token = ApiToken.objects.select_related("user").filter(key_hash=hash_token(raw)).first()
    now = timezone.now()
    if token is None or token.expires_at <= now or not token.user.is_active:
        return None
    if token.last_used_at is None or now - token.last_used_at >= TOUCH_INTERVAL:
        ApiToken.objects.filter(pk=token.pk).update(last_used_at=now, expires_at=now + TOKEN_LIFETIME)
    return token.user


def revoke_token(raw):
    """Sign one phone out by deleting its token."""
    if raw:
        ApiToken.objects.filter(key_hash=hash_token(raw)).delete()
