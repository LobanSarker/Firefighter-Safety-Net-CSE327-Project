"""Slow down password guessing on the app's sign-in endpoint.

After MAX_FAILURES wrong passwords for one username from one address, that pair is
refused for WINDOW. The counts live in Django's cache, not the database.
"""
import hashlib
from datetime import timedelta

from django.core.cache import cache

MAX_FAILURES = 10
WINDOW = timedelta(minutes=15)


def _key(username, address):
    text = f"{(username or '').strip().lower()}|{address or ''}"
    return "mobile-login-failures:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def is_locked(username, address):
    return cache.get(_key(username, address), 0) >= MAX_FAILURES


def record_failure(username, address):
    key = _key(username, address)
    cache.add(key, 0, timeout=int(WINDOW.total_seconds()))
    try:
        cache.incr(key)
    except ValueError:  # the entry expired between add() and incr()
        cache.set(key, 1, timeout=int(WINDOW.total_seconds()))


def clear(username, address):
    cache.delete(_key(username, address))
