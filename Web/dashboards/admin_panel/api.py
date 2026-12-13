"""Approve/reject endpoint (called by static/dashboards/js/app.js).

    review_verification   POST /api/verifications/<id>/decision/   {"decision": "approved", "note": "..."}
"""
from django.http import JsonResponse
from django.shortcuts import get_object_or_404

from ..core.access import api_post
from ..core.http import json_body
from ..core.roles import Role
from ..models import SiteVerification
from . import actions


@api_post(Role.PLATFORM_ADMIN)
def review_verification(request, verification_id):
    payload = json_body(request)
    get_object_or_404(SiteVerification, pk=verification_id)
    verification = actions.review_verification(
        verification_id, payload.get("decision"), request.user, str(payload.get("note", ""))[:255],
    )
    return JsonResponse({"id": verification.pk, "status": verification.status, "message": "Verification decision saved."})
