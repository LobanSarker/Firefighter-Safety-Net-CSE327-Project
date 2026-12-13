"""Decide verification requests. One transaction, audited."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from ..core import audit
from ..models import SiteVerification
from ..sites.actions import refresh_site_status


@transaction.atomic
def review_verification(verification_id, decision, actor, note=""):
    """Approve or reject a pending request; a rejection needs a reason.

    The decision is final: a request that was already decided cannot be changed.
    The linked site (if any) gets the same verification status.
    """
    if decision not in (SiteVerification.Status.APPROVED, SiteVerification.Status.REJECTED):
        raise ValidationError("Decision must be approved or rejected.")
    if decision == SiteVerification.Status.REJECTED and not note.strip():
        raise ValidationError("Add a short reason when rejecting a verification request.")
    # of=("self",) locks only the request row (PostgreSQL needs this with select_related).
    request = SiteVerification.objects.select_for_update(of=("self",)).select_related("site").get(pk=verification_id)
    if request.status != SiteVerification.Status.PENDING:
        raise ValidationError("This verification request has already been decided.")

    previous = request.status
    request.status = decision
    request.reviewed_by = actor
    request.decided_at = timezone.now()
    request.review_note = note[:255]
    request.save()
    if request.site_id:
        request.site.verification_status = decision
        request.site.save(update_fields=["verification_status", "updated_at"])
        refresh_site_status(request.site)
    audit.record(
        "verification_reviewed", actor=actor, site=request.site,
        from_status=previous, to_status=decision,
        details={"request_id": request.pk, "note": request.review_note},
    )
    return request
