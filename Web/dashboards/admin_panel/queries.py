"""Everything the admin panel shows. Never changes data."""
from datetime import timedelta
from statistics import median

from django.contrib.auth import get_user_model
from django.db.models import Count
from django.utils import timezone

from ..core import config
from ..core.access import role_of
from ..core.display import add_bar_widths, display_name
from ..models import (
    Alert,
    AuditEvent,
    Device,
    FireStation,
    HazardClass,
    OwnerProfile,
    Site,
    SiteMembership,
    StationMembership,
)
from . import documents


def pending_verifications():
    """Pending requests, each with the submitted information and documents to check."""
    return [
        {
            "id": request.pk,
            "kind": request.kind,
            "name": request.name,
            "detail": request.detail,
            "submitted": timezone.localtime(request.submitted_at).strftime("%d %b, %H:%M"),
            "info": documents.submitted_information(request),
            "documents": documents.documents_for(request),
        }
        for request in documents.pending_requests()
    ]


def user_rows():
    """One row per account for the users table: role, site and station links, document flag."""
    users = list(get_user_model().objects.prefetch_related("groups", "fire_safety_sites").order_by("username"))
    user_ids = [user.pk for user in users]
    with_document = set(
        OwnerProfile.objects.filter(user_id__in=user_ids).exclude(verification_document="")
        .values_list("user_id", flat=True)
    )
    station_by_user = {}
    for user_id, station_id in StationMembership.objects.filter(user_id__in=user_ids).order_by("id").values_list("user_id", "station_id"):
        station_by_user.setdefault(user_id, station_id)
    guard_site_by_user = {}
    for user_id, site_id in SiteMembership.objects.filter(
        user_id__in=user_ids, role=SiteMembership.Role.GUARD,
    ).order_by("id").values_list("user_id", "site_id"):
        guard_site_by_user.setdefault(user_id, site_id)

    rows = []
    for user in users:
        owned = [site.name for site in user.fire_safety_sites.all()]
        rows.append({
            "id": user.pk,
            "name": display_name(user),
            "username": user.get_username(),
            "email": user.email,
            "role": role_of(user),
            "site": f"{len(owned)} sites" if len(owned) > 1 else (owned[0] if owned else "—"),
            "active": user.is_active,
            "has_document": user.pk in with_document,
            "station_id": station_by_user.get(user.pk),
            "guard_site_id": guard_site_by_user.get(user.pk),
        })
    return rows


def hazard_classes():
    """The hazard catalogue with how many stored materials use each class."""
    return [
        {"name": item.name, "examples": item.examples, "note": item.note, "materials": item.material_count}
        for item in HazardClass.objects.filter(active=True).annotate(material_count=Count("materials"))
    ]


def model_targets():
    """The minimum recall/precision the fire-detection model must reach."""
    return config.setting("model_targets")


def model_versions():
    """Detection model versions, each marked with whether it meets the targets."""
    targets = model_targets()
    versions = config.setting("model_versions")
    for version in versions:
        version["meets_target"] = version["recall"] >= targets["recall"] and version["precision"] >= targets["precision"]
    return versions


def platform_analytics():
    """Platform-wide figures for the last 30 days."""
    cutoff = timezone.now() - timedelta(days=30)
    alerts30 = Alert.objects.filter(detected_at__gte=cutoff)
    count = alerts30.count()
    filtered = alerts30.filter(status__in=(Alert.Status.FALSE_ALARM, Alert.Status.MONITORING, Alert.Status.CANCELLED)).count()
    decisions = AuditEvent.objects.filter(action__in=("confirm", "monitor", "false_alarm"), created_at__gte=cutoff)
    verification_seconds = [
        (event.created_at - event.alert.detected_at).total_seconds()
        for event in decisions.select_related("alert") if event.alert_id
    ]
    outcomes = add_bar_widths([
        {"label": "False alarm (operator)", "value": alerts30.filter(status=Alert.Status.FALSE_ALARM).count()},
        {"label": "Monitor only", "value": alerts30.filter(status=Alert.Status.MONITORING).count()},
        {"label": "Cancelled by guard", "value": alerts30.filter(status=Alert.Status.CANCELLED).count()},
        {"label": "Sent to fire station", "value": alerts30.filter(
            status__in=(Alert.Status.ESCALATED, Alert.Status.CLOSED),
        ).count()},
    ])
    cameras = Device.objects.filter(kind=Device.Kind.CAMERA)
    sensors = Device.objects.filter(kind=Device.Kind.HEAT_SENSOR)
    return {
        "sites_live": Site.objects.filter(verification_status=Site.VerificationStatus.APPROVED).count(),
        "cameras_online": f"{cameras.filter(online=True).count()} / {cameras.count()}",
        "sensors_online": f"{sensors.filter(online=True).count()} / {sensors.count()}",
        "stations": FireStation.objects.count(),
        "alerts_30d": count,
        "false_filtered": f"{round(filtered * 100 / count) if count else 0}%",
        "median_verify": f"{int(median(verification_seconds)) if verification_seconds else 0} s",
        "outcomes": outcomes,
    }
