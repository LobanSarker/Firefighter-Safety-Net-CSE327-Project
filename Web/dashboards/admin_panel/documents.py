"""Submitted information and supporting documents for verification requests.

The platform admin opens a pending verification on the admin panel and sees two lists:

* **Submitted information** - what the owner or station entered (name, address, owner,
  zones, devices, ...), read from the verification request and its linked site.
* **Documents** - the paperwork that came with the request.

Real document uploads per request are not built yet, so every request gets a set of
**fake template documents** (trade licence, fire safety licence, ...). They are filled in
with the request's own details and carry a large "SAMPLE" watermark. Each document has a
stable number based on the request ID, so the same request always shows the same papers.

If the site owner uploaded a real supporting file during account setup, it is listed too,
with a link to the existing admin-only download.

To switch to real documents later, replace `_template_documents()` with a query for the
uploaded files; the admin panel and the document page only need the same dictionary keys.
"""

import re
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from ..core.display import display_name
from ..models import Device, FireStation, OwnerProfile, SiteVerification


# ---------------------------------------------------------------------------
# Fake document templates
# ---------------------------------------------------------------------------
# Each entry describes one kind of document. "fields" lists the rows printed on the
# document; their values are filled in by `_document_values()` below.
# The issuer names are generic on purpose - these are demo papers, not real ones.

PREMISES_DOCUMENTS = [
    {
        "slug": "trade-licence",
        "title": "Trade licence",
        "issuer": "City Corporation - Trade Licence Office (sample)",
        "prefix": "TL",
        "fields": ["Business name", "Business type", "Business address", "Licence holder", "Valid until"],
    },
    {
        "slug": "fire-safety-licence",
        "title": "Fire safety licence",
        "issuer": "Fire Service Licensing Office (sample)",
        "prefix": "FSL",
        "fields": ["Premises name", "Premises address", "Occupancy type", "Fire extinguishers", "Valid until"],
    },
    {
        "slug": "floor-plan",
        "title": "Building floor plan and exits",
        "issuer": "Submitted by the owner (sample)",
        "prefix": "FP",
        "fields": ["Premises name", "Premises address", "Risk zones", "Cameras", "Heat sensors", "Marked exits"],
    },
    {
        "slug": "owner-id",
        "title": "Owner national ID card",
        "issuer": "National ID Registration Office (sample)",
        "prefix": "NID",
        "fields": ["Full name", "ID number", "Date of birth", "Address"],
    },
]

STATION_DOCUMENTS = [
    {
        "slug": "station-registration",
        "title": "Fire station registration certificate",
        "issuer": "Fire Service Headquarters - Registration Office (sample)",
        "prefix": "FSR",
        "fields": ["Station name", "Station code", "Location", "Registered on"],
    },
    {
        "slug": "officer-appointment",
        "title": "Officer-in-charge appointment letter",
        "issuer": "Fire Service Headquarters - Personnel Office (sample)",
        "prefix": "APT",
        "fields": ["Officer name", "Posting", "Rank", "Effective from"],
    },
    {
        "slug": "equipment-inventory",
        "title": "Equipment and vehicle inventory",
        "issuer": "Submitted by the station (sample)",
        "prefix": "INV",
        "fields": ["Station name", "Fire tenders", "Water tankers", "Breathing apparatus sets", "Last inspected"],
    },
]


# ---------------------------------------------------------------------------
# Public helpers used by admin_panel/queries.py and admin_panel/views.py
# ---------------------------------------------------------------------------

def submitted_information(request):
    """Return [(label, value), ...] describing what was submitted with this request."""
    rows = [
        ("Request type", request.kind),
        ("Name", request.name),
        ("Details", request.detail or "Not provided"),
        ("Submitted on", timezone.localtime(request.submitted_at).strftime("%d %b %Y, %H:%M")),
    ]

    site = request.site
    if site is not None:
        # The request came from the site planner, so the full site record is available.
        devices = list(site.devices.all())
        owner = site.owner
        profile = OwnerProfile.objects.filter(user=owner).first() if owner else None
        rows += [
            ("Site type", site.site_type),
            ("Address", site.address),
            ("GPS location", f"{site.lat:.5f}, {site.lng:.5f}"),
            ("Camera setup", site.get_camera_setup_display()),
            ("Risk zones", str(site.zones.count())),
            ("Cameras", str(sum(1 for d in devices if d.kind == Device.Kind.CAMERA))),
            ("Heat sensors", str(sum(1 for d in devices if d.kind == Device.Kind.HEAT_SENSOR))),
            ("Owner", _owner_name(request)),
            ("Owner email", owner.email if owner and owner.email else "Not provided"),
            ("Organisation", profile.organization_name if profile and profile.organization_name else "Not provided"),
            ("Phone", profile.phone if profile and profile.phone else "Not provided"),
        ]
    elif _is_station(request):
        station = FireStation.objects.filter(name=request.name).first()
        rows += [
            ("Officer in charge", _detail_value(request.detail, "officer") or "Not provided"),
            ("Station code", station.code if station else "Not assigned yet"),
        ]
    else:
        rows.append(("Owner", _owner_name(request)))
    return rows


def documents_for(request):
    """Return the documents attached to a verification request.

    Every dict has: slug, title, issuer, number, url, sample (True for fake templates).
    """
    documents = []
    for template in _template_documents(request):
        documents.append({
            "slug": template["slug"],
            "title": template["title"],
            "issuer": template["issuer"],
            "number": _document_number(request, template),
            "url": reverse("dashboards:verification_document", args=[request.pk, template["slug"]]),
            "sample": True,
        })

    # A real file uploaded by the owner during account setup, if there is one.
    owner = request.site.owner if request.site_id and request.site else None
    if owner and OwnerProfile.objects.filter(user=owner).exclude(verification_document="").exists():
        documents.append({
            "slug": "owner-upload",
            "title": "Owner's uploaded supporting document",
            "issuer": "Uploaded by the owner",
            "number": "",
            "url": reverse("dashboards:owner_document_download", args=[owner.pk]),
            "sample": False,
        })
    return documents


def render_document(request, slug):
    """Return the context for one fake document page, or None if the slug is unknown."""
    template = next((t for t in _template_documents(request) if t["slug"] == slug), None)
    if template is None:
        return None
    values = _document_values(request)
    return {
        "verification": request,
        "document": {
            "title": template["title"],
            "issuer": template["issuer"],
            "number": _document_number(request, template),
            "issued": timezone.localtime(request.submitted_at).strftime("%d %B %Y"),
            "rows": [(label, values.get(label, "-")) for label in template["fields"]],
        },
    }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _is_station(request):
    return request.kind.strip().lower() == "fire station"


def _template_documents(request):
    """Pick the document set for a premises or a fire station request."""
    return STATION_DOCUMENTS if _is_station(request) else PREMISES_DOCUMENTS


def _document_number(request, template):
    """A stable fake reference such as TL-2026-000002 (prefix, year, request ID)."""
    year = timezone.localtime(request.submitted_at).year
    return f"{template['prefix']}-{year}-{request.pk:06d}"


def _detail_value(detail, key):
    """Pull "Name" out of a detail string like "Mirpur 10 · owner: Name · 6 zones"."""
    match = re.search(rf"{key}\s*:\s*([^·]+)", detail or "", flags=re.IGNORECASE)
    return match.group(1).strip() if match else ""


def _owner_name(request):
    owner = request.site.owner if request.site_id and request.site else None
    if owner:
        return display_name(owner)
    return _detail_value(request.detail, "owner") or "Not provided"


def _document_values(request):
    """Every value any fake document might print, keyed by its field label."""
    submitted = timezone.localtime(request.submitted_at)
    valid_until = (submitted + timedelta(days=365)).strftime("%d %B %Y")  # one year, safe on 29 Feb
    site = request.site
    address = site.address if site else (request.detail.split("·")[0].strip() if request.detail else "-")
    devices = list(site.devices.all()) if site else []
    zone_count = site.zones.count() if site else _zone_count_from_detail(request.detail)
    station = FireStation.objects.filter(name=request.name).first() if _is_station(request) else None

    return {
        # Premises documents
        "Business name": request.name,
        "Premises name": request.name,
        "Business type": site.site_type if site else "Commercial premises",
        "Occupancy type": site.site_type if site else "Commercial premises",
        "Business address": address,
        "Premises address": address,
        "Address": address,
        "Licence holder": _owner_name(request),
        "Full name": _owner_name(request),
        "Valid until": valid_until,
        "Fire extinguishers": str(max(2, zone_count)),
        "Risk zones": str(zone_count),
        "Cameras": str(sum(1 for d in devices if d.kind == Device.Kind.CAMERA)) if site else "-",
        "Heat sensors": str(sum(1 for d in devices if d.kind == Device.Kind.HEAT_SENSOR)) if site else "-",
        "Marked exits": "2 (front and rear)",
        "ID number": f"XXXX XXX {request.pk:03d}0",  # masked, as a real ID would be
        "Date of birth": "01 January 1980",
        # Fire station documents
        "Station name": request.name,
        "Station code": station.code if station else "Not assigned yet",
        "Location": request.name.replace(" Fire Station", "") + ", Dhaka",
        "Registered on": submitted.strftime("%d %B %Y"),
        "Officer name": _detail_value(request.detail, "officer") or "Not provided",
        "Posting": request.name,
        "Rank": "Station Officer",
        "Effective from": submitted.strftime("%d %B %Y"),
        "Fire tenders": "2",
        "Water tankers": "1",
        "Breathing apparatus sets": "6",
        "Last inspected": submitted.strftime("%d %B %Y"),
    }


def _zone_count_from_detail(detail):
    """Read "6 zones" from a detail string; 0 when it is not there."""
    match = re.search(r"(\d+)\s+zones?", detail or "")
    return int(match.group(1)) if match else 0


def pending_requests():
    """Pending requests with their site, owner and devices loaded in few queries."""
    return (
        SiteVerification.objects.filter(status=SiteVerification.Status.PENDING)
        .select_related("site", "site__owner")
        .prefetch_related("site__devices")
    )
