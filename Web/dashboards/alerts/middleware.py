"""Escalate expired alerts while people use the website or the mobile app.

Free hosting plans cannot always run a scheduled job every few seconds, so each request
also checks the deadlines (at most every CHECK_EVERY_SECONDS, see alerts/deadlines.py).
The check runs before the view, so the page or app sees the escalated alert at once.
Turn it off with PROCESS_DEADLINES_ON_REQUEST=False when a real scheduler runs instead.
"""
import logging

from django.conf import settings

from .deadlines import process_alert_deadlines_if_due

logger = logging.getLogger(__name__)


class DeadlineMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if getattr(settings, "PROCESS_DEADLINES_ON_REQUEST", False):
            try:
                process_alert_deadlines_if_due()
            except Exception:  # a failed check must never break the page itself
                logger.exception("Deadline check during a request failed")
        return self.get_response(request)
