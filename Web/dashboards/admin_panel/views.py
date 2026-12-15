"""Platform admin pages.

    admin_panel               /admin-panel/                                      the whole admin dashboard
    owner_document_download   /admin-panel/users/<id>/owner-document/            an owner's uploaded file
    verification_document     /admin-panel/verifications/<id>/documents/<slug>/  one supporting document

The panel's forms post to accounts/ (create account, change role) and admin_panel/api.py.
"""
import logging
from pathlib import Path

from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render

from ..accounts.forms import CreateUserForm
from ..core.access import role_required
from ..core.roles import ROLE_NAMES, Role
from ..models import FireStation, OwnerProfile, Site, SiteVerification
from . import documents, queries

logger = logging.getLogger(__name__)


@role_required(Role.PLATFORM_ADMIN)
def admin_panel(request):
    return render(request, "dashboards/admin_panel.html", {
        "active": "admin",
        "pending": queries.pending_verifications(),
        "users": queries.user_rows(),
        "roles": ROLE_NAMES,
        "stations": FireStation.objects.order_by("name"),
        "sites": Site.objects.order_by("name"),
        "create_form": CreateUserForm(allow_platform_admin=request.user.is_superuser),
        "hazard_classes": queries.hazard_classes(),
        "models": queries.model_versions(),
        "targets": queries.model_targets(),
        "stats": queries.platform_analytics(),
    })


@role_required(Role.PLATFORM_ADMIN)
def owner_document_download(request, user_id):
    """Stream an owner's private supporting document, to platform admins only."""
    profile = OwnerProfile.objects.filter(user_id=user_id).first()
    document = profile.verification_document if profile else None
    if not document:
        raise Http404("No supporting document was uploaded.")
    try:
        document_file = document.open("rb")
    except (OSError, ValueError) as exc:
        logger.warning("Owner document for user %s is unavailable: %s", user_id, exc)
        raise Http404("The supporting document is unavailable.") from exc
    return FileResponse(document_file, as_attachment=True, filename=Path(document.name).name)


@role_required(Role.PLATFORM_ADMIN)
def verification_document(request, verification_id, slug):
    """Show one supporting document of a verification request (a generated template for now)."""
    verification = get_object_or_404(SiteVerification.objects.select_related("site", "site__owner"), pk=verification_id)
    context = documents.render_document(verification, slug)
    if context is None:
        raise Http404("Document not found")
    return render(request, "dashboards/verification_document.html", context)
