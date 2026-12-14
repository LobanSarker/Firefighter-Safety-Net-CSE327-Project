"""Database queries and template adapters for the dashboard pages.

Operational records come from relational models. Demo-only landing-page copy, templates,
and pricing remain in DemoDataset rows so the pages can be populated without Python seed
constants.
"""
import math
from copy import deepcopy
from datetime import timedelta
from statistics import median

from django.core.exceptions import ImproperlyConfigured
from django.db.models import Count, Prefetch, Q
from django.db.utils import DatabaseError
from django.utils import timezone

from .models import (
    Alert,
    AccountSetup,
    AuditEvent,
    Device,
    DeviceMaintenance,
    FireStation,
    Hazard,
    HazardClass,
    Incident,
    IncidentUpdate,
    OwnerProfile,
    ResponseTeam,
    Site,
    SiteMembership,
    SiteVerification,
    StationMembership,
)
from .permissions import ROLE_NAMES
from . import verification_documents


SITE_STATUS_LABELS = {
    "normal": "All normal",
    "review": "Control room checking",
    "guard": "Fire confirmed · guard checking",
    "escalated": "Incident open at station",
}
DETECTION_LABELS = {
    "camera_heat": "Camera + heat",
    "heat_only": "Heat warning",
    "camera_only": "Camera only",
}
STATUS_LABELS = {
    "pending": "Waiting for operator",
    "guard": "Guard countdown",
    "monitoring": "Monitoring",
    "false_alarm": "False alarm",
    "cancelled": "Cancelled by guard",
    "escalated": "Incident open at station",
    "closed": "Incident closed",
}
SEVERITY_ORDER = {"High": 0, "Medium": 1, "Low": 2}
DEVICE_STALE_AFTER = timedelta(minutes=15)


def _dataset(key):
    """Load static display/configuration data from the database."""
    from .models import DemoDataset

    try:
        return deepcopy(DemoDataset.objects.values_list("payload", flat=True).get(key=key))
    except DemoDataset.DoesNotExist as exc:
        raise ImproperlyConfigured(f"Demo dataset '{key}' is missing; run seed_demo_data.") from exc
    except DatabaseError as exc:
        raise ImproperlyConfigured("The application database is unavailable.") from exc


def recommend(zone, threshold):
    total = zone["ignition"] + zone["fuel"] + zone["people"] + zone["value"]
    zone["total"] = total
    zone["critical"] = total >= threshold or zone["fuel"] == 3
    zone["recommendation"] = "Camera + heat sensor" if zone["critical"] else "Heat sensor only"
    return zone


def hardware_estimate(zones, price_book, sensors_per_board):
    cameras = sum(1 for zone in zones if zone["critical"])
    heat_only = len(zones) - cameras
    boards = math.ceil(heat_only / sensors_per_board)
    items = [
        {"item": "Camera + heat node (ESP32-CAM + DS18B20)", "qty": cameras, "unit": price_book["camera_node"]},
        {"item": "Heat sensor (DS18B20)", "qty": heat_only, "unit": price_book["heat_sensor"]},
        {"item": "ESP32 board for heat sensors", "qty": boards, "unit": price_book["sensor_board"]},
        {"item": "Guard-post box (button + buzzer)", "qty": 1, "unit": price_book["guard_box"], "estimate": True},
        {"item": "Cables, power adapters, mounting", "qty": 1, "unit": price_book["cables"], "estimate": True},
    ]
    for line in items:
        line["total"] = line["qty"] * line["unit"]
    return {"items": items, "total": sum(line["total"] for line in items)}


def _floor_plan_url(site):
    """Link to the permission-checked floor plan view, or "" when none was uploaded."""
    if site is None or not site.floor_plan:
        return ""
    from django.urls import reverse

    return reverse("dashboards:site_floor_plan", args=[site.pk])


def _site_dict(site, threshold, price_book, sensors_per_board):
    zones = [
        {
            "id": zone.pk,
            "name": zone.name,
            "ignition": zone.ignition,
            "fuel": zone.fuel,
            "people": zone.people,
            "value": zone.value,
            "temp": zone.temperature,
            "offline": zone.offline,
            "simulated": zone.simulated,
        }
        for zone in site.zones.all()
    ]
    for zone in zones:
        recommend(zone, threshold)
    hazards = [
        {
            "id": hazard.pk,
            "material": hazard.material,
            "hazard_class": hazard.hazard_class.name,
            "quantity": hazard.quantity,
            "zone": hazard.zone.name if hazard.zone_id else "—",
        }
        for hazard in site.hazards.select_related("zone", "hazard_class").all()
    ]
    reviewed = site.hazards_reviewed or timezone.localdate()
    age_days = max(0, (timezone.localdate() - reviewed).days)
    return {
        "id": site.pk,
        "name": site.name,
        "type": site.site_type,
        "address": site.address,
        "lat": site.lat,
        "lng": site.lng,
        "guard_post": site.guard_post,
        "status": site.status,
        "status_label": SITE_STATUS_LABELS[site.status],
        "verification_status": site.verification_status,
        "hazards_reviewed": reviewed,
        "hazards_age_days": age_days,
        "hazards_overdue": age_days > 90,
        "zones": zones,
        "hazards": hazards,
        "floor_plan_url": _floor_plan_url(site),
        "floor_plan_is_pdf": site.floor_plan.name.lower().endswith(".pdf") if site.floor_plan else False,
        "relay_address": site.relay_address,
        "alarm_location": site.alarm_location,
        "camera_count": sum(1 for zone in zones if zone["critical"]),
        "sensor_count": len(zones),
        "offline_count": sum(1 for zone in zones if zone["offline"]),
        "estimate": hardware_estimate(zones, price_book, sensors_per_board),
    }


def sites(user=None):
    threshold = critical_total()
    price_book = prices()
    board_capacity = sensors_per_board()
    query = Site.objects.prefetch_related("zones", "hazards__zone", "hazards__hazard_class")
    if user is not None and not user.is_superuser:
        query = query.filter(Q(owner=user) | Q(memberships__user=user, memberships__role=SiteMembership.Role.OWNER)).distinct()
    return [_site_dict(site, threshold, price_book, board_capacity) for site in query]


def site(site_id, user=None):
    query = Site.objects.filter(pk=site_id)
    if user is not None and not user.is_superuser:
        query = query.filter(Q(owner=user) | Q(memberships__user=user, memberships__role=SiteMembership.Role.OWNER)).distinct()
    found = query.prefetch_related("zones", "hazards__zone", "hazards__hazard_class").first()
    if found is None:
        return None
    return _site_dict(found, critical_total(), prices(), sensors_per_board())


def device_health_status(device, now=None):
    """Classify a device from its heartbeat and zone status; missing heartbeats are stale."""
    now = now or timezone.now()
    if not device.online or (device.zone_id and device.zone.offline):
        return "offline"
    if device.last_seen is None or device.last_seen < now - DEVICE_STALE_AFTER:
        return "stale"
    return "online"


def _annotate_device_health(devices):
    now = timezone.now()
    for device in devices:
        device.health_status = device_health_status(device, now)
    return devices


def site_devices(site_id):
    """Return all site devices with their live health labels for owner maintenance."""
    devices = list(
        Device.objects.filter(site_id=site_id).select_related("zone").order_by("identifier")
    )
    return _annotate_device_health(devices)


def camera_devices(site_id):
    """Return configured cameras and their browser stream settings for an owner view."""
    return _annotate_device_health(list(
        Device.objects.filter(site_id=site_id, kind=Device.Kind.CAMERA)
        .select_related("zone").order_by("identifier")
    ))


def heat_sensor_devices(site_id):
    """Return each heat sensor with its latest database reading and device heartbeat."""
    return _annotate_device_health(list(
        Device.objects.filter(site_id=site_id, kind=Device.Kind.HEAT_SENSOR)
        .select_related("zone").order_by("identifier")
    ))


def site_sensor_readings(site):
    """Return the latest stored heat values for one already-authorized site."""
    readings = []
    for device in Device.objects.filter(
        site=site, kind=Device.Kind.HEAT_SENSOR,
    ).select_related("zone").order_by("identifier"):
        last_seen = timezone.localtime(device.last_seen).isoformat() if device.last_seen else None
        health = device_health_status(device)
        readings.append({
            "id": device.pk,
            "health": health,
            "online": health == "online",
            "temperature": device.zone.temperature if device.zone_id else None,
            "last_seen": last_seen,
            "simulated": device.zone.simulated if device.zone_id else False,
        })
    return readings


def site_device_health(site):
    """Return camera and sensor heartbeat state for the monitoring panel."""
    rows = []
    devices = Device.objects.filter(
        site=site, kind__in=(Device.Kind.CAMERA, Device.Kind.HEAT_SENSOR),
    ).select_related("zone").order_by("identifier")
    for device in devices:
        rows.append({
            "id": device.pk,
            "health": device_health_status(device),
            "last_seen": timezone.localtime(device.last_seen).isoformat() if device.last_seen else None,
        })
    return rows


def device_maintenance_history(site_id, limit=20):
    """Show recent maintenance records without exposing another site's devices."""
    return DeviceMaintenance.objects.filter(
        device__site_id=site_id,
    ).select_related("device", "performed_by").order_by("-performed_at", "-id")[:limit]


def site_guard_access(site_id):
    """Separate active guard memberships from invitations that still need setup."""
    active = SiteMembership.objects.filter(
        site_id=site_id, role=SiteMembership.Role.GUARD,
    ).select_related("user").order_by("user__last_name", "user__first_name", "user__username")
    pending = AccountSetup.objects.filter(
        site_id=site_id,
        role="Security guard",
        accepted_at__isnull=True,
        expires_at__gt=timezone.now(),
    ).select_related("user").order_by("-created_at")
    return {
        "active": [
            {"name": membership.user.get_full_name() or membership.user.get_username(),
             "email": membership.user.email, "active": membership.user.is_active}
            for membership in active
        ],
        "pending": [setup.user.email for setup in pending],
    }


def guard_monitoring_sites(user):
    """Return camera and heat-sensor devices only for sites assigned to this guard."""
    sites = Site.objects.all() if user.is_superuser else Site.objects.filter(
        memberships__user=user,
        memberships__role=SiteMembership.Role.GUARD,
    ).distinct()
    sites = sites.prefetch_related(
        Prefetch("devices", queryset=Device.objects.select_related("zone").order_by("identifier"))
    ).order_by("name")
    result = []
    for site in sites:
        devices = list(site.devices.all())
        _annotate_device_health(devices)
        result.append({
            "site": site,
            "cameras": [device for device in devices if device.kind == Device.Kind.CAMERA],
            "heat_sensors": [device for device in devices if device.kind == Device.Kind.HEAT_SENSOR],
        })
    return result


def firefighter_monitoring_station_ids(user):
    """Return station IDs the firefighter is assigned to; superusers can inspect all."""
    if user.is_superuser:
        return list(FireStation.objects.values_list("pk", flat=True))
    return list(user.station_memberships.filter(
        role=StationMembership.Role.FIREFIGHTER,
    ).values_list("station_id", flat=True))


def firefighter_service_station(user, site):
    """Resolve an approved owner site to its nearest station if the user serves it."""
    if site.verification_status != Site.VerificationStatus.APPROVED:
        return None
    station_ids = set(firefighter_monitoring_station_ids(user))
    stations = list(FireStation.objects.all())
    if not station_ids or not stations:
        return None
    nearest = min(
        stations,
        key=lambda station: distance_km(site.lat, site.lng, station.lat, station.lng),
    )
    return nearest if nearest.pk in station_ids else None


def firefighter_monitoring_sites(user):
    """List approved sites served by the firefighter's stations.

    Cameras stay available at all times, even while the station has an active incident.
    """
    station_ids = firefighter_monitoring_station_ids(user)
    stations = list(FireStation.objects.all())
    if not station_ids or not stations:
        return []
    station_ids = set(station_ids)
    result = []
    site_query = Site.objects.filter(
        verification_status=Site.VerificationStatus.APPROVED,
    ).prefetch_related(
        Prefetch("devices", queryset=Device.objects.select_related("zone").order_by("identifier"))
    ).order_by("name")
    for site in site_query:
        nearest = min(
            stations,
            key=lambda station: distance_km(site.lat, site.lng, station.lat, station.lng),
        )
        if nearest.pk not in station_ids:
            continue
        devices = list(site.devices.all())
        _annotate_device_health(devices)
        result.append({
            "site": site,
            "cameras": [device for device in devices if device.kind == Device.Kind.CAMERA],
            "heat_sensors": [device for device in devices if device.kind == Device.Kind.HEAT_SENSOR],
        })
    return result


def zone_templates():
    return _dataset("zone_templates")


def hazard_class_names():
    return list(HazardClass.objects.filter(active=True).values_list("name", flat=True))


def critical_total():
    return _dataset("critical_total")


def prices():
    return _dataset("prices")


def sensors_per_board():
    return _dataset("sensors_per_board")


def _alert_dict(alert, now):
    """Adapt one alert row to the field names expected by the dashboard templates."""
    verify_left = max(0, int((alert.verification_deadline - now).total_seconds())) if alert.verification_deadline else 0
    guard_left = max(0, int((alert.guard_deadline - now).total_seconds())) if alert.guard_deadline else 0
    return {
        "id": alert.pk,
        "site_id": alert.site_id,
        "site": alert.site_name,
        "zone": alert.zone_name,
        "detection": alert.detection,
        "detection_label": DETECTION_LABELS.get(alert.detection, "Unknown detection"),
        "confidence": alert.confidence,
        "temp": alert.temperature,
        "temp_trend": alert.temp_trend,
        "severity": alert.severity,
        "spreading": alert.spreading,
        "status": alert.status,
        "status_label": STATUS_LABELS.get(alert.status, alert.status.title()),
        "seconds_left": verify_left,
        "guard_seconds_left": guard_left,
        "detected": timezone.localtime(alert.detected_at).strftime("%H:%M:%S"),
        "detected_at": alert.detected_at,
        "updated_at": alert.updated_at,
        "camera": alert.camera or None,
        "nearest_camera": alert.nearest_camera or None,
        "verdict_by": alert.verdict_label or (alert.verdict_by.get_full_name() if alert.verdict_by_id else "Operator"),
        "verdict_at": timezone.localtime(alert.updated_at).strftime("%H:%M:%S"),
        "note": alert.note,
        "relay_address": alert.site.relay_address if alert.site_id else "",
        "alarm_location": alert.site.alarm_location if alert.site_id else "",
    }


def alerts():
    now = timezone.now()
    return [
        _alert_dict(alert, now)
        for alert in Alert.objects.select_related("site", "verdict_by").order_by("-detected_at")
    ]


def alert(alert_id):
    row = Alert.objects.select_related("site", "verdict_by").filter(pk=alert_id).first()
    if row is None:
        return None
    result = _alert_dict(row, timezone.now())
    # When the operator last sounded the site's local alarm for this alert, if ever.
    sent = AuditEvent.objects.filter(alert=row, action="alarm_triggered").order_by("-created_at").first()
    result["alarm_sent_at"] = timezone.localtime(sent.created_at).strftime("%H:%M:%S") if sent else ""
    return result


def alerts_for_site(site_id):
    now = timezone.now()
    return [
        _alert_dict(row, now)
        for row in Alert.objects.filter(
            site_id=site_id,
            status__in=(Alert.Status.GUARD, Alert.Status.ESCALATED),
        ).select_related("site", "verdict_by").order_by("-detected_at")
    ]


def alerts_for_guard(user):
    now = timezone.now()
    query = Alert.objects.filter(status=Alert.Status.GUARD)
    if not user.is_superuser:
        query = query.filter(
            site__memberships__user=user,
            site__memberships__role=SiteMembership.Role.GUARD,
        ).distinct()
    return [
        _alert_dict(row, now)
        for row in query.select_related("site", "verdict_by").order_by("-detected_at")
    ]


def control_room_metrics():
    today = timezone.localdate()
    closed_today = Alert.objects.filter(
        status__in=(
            Alert.Status.MONITORING,
            Alert.Status.FALSE_ALARM,
            Alert.Status.CANCELLED,
            Alert.Status.ESCALATED,
            Alert.Status.CLOSED,
        ),
        updated_at__date=today,
    ).count()
    cutoff = timezone.now() - timedelta(days=30)
    durations = [
        (event.created_at - event.alert.detected_at).total_seconds()
        for event in AuditEvent.objects.filter(
            action__in=("confirm", "monitor", "false_alarm", "escalate", "owner_escalate", "override"),
            created_at__gte=cutoff,
        ).select_related("alert")
        if event.alert_id
        and event.created_at >= event.alert.detected_at
    ]
    return {
        "closed_today": closed_today,
        "median_verdict_seconds": int(median(durations)) if durations else None,
        "has_verdict_samples": bool(durations),
    }


def distance_km(lat1, lng1, lat2, lng2):
    radius = 6371
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * radius * math.asin(math.sqrt(a)), 1)


def station(user=None):
    query = FireStation.objects.all()
    if user is not None and not user.is_superuser:
        query = query.filter(memberships__user=user).distinct()
    obj = query.order_by("name").first()
    if obj is None:
        from django.core.exceptions import PermissionDenied

        raise PermissionDenied("Ask a platform administrator to assign your account to a fire station.")
    return {"id": obj.pk, "name": obj.name, "code": obj.code, "lat": obj.lat, "lng": obj.lng}


def incidents(station_id=None, user=None):
    now = timezone.now()
    query = Incident.objects.filter(status=Incident.Status.ACTIVE).select_related("site", "station").prefetch_related(
        "hazards", "teams", "updates__author", "updates__acknowledgements",
    )
    if station_id is not None:
        query = query.filter(station_id=station_id)
    result = []
    for incident in query:
        hazards = [
            {"material": h.material, "hazard_class": h.hazard_class, "quantity": h.quantity, "zone": h.zone_name}
            for h in incident.hazards.all()
        ]
        updates = []
        for update in list(incident.updates.all())[:5]:
            acknowledgements = list(update.acknowledgements.all())
            updates.append({
                "id": update.pk,
                "author": update.author.get_full_name() or update.author.get_username(),
                "message": update.message,
                "created_at": timezone.localtime(update.created_at),
                "acknowledged": any(ack.user_id == getattr(user, "pk", None) for ack in acknowledgements),
                "ack_count": len(acknowledgements),
            })
        result.append({
            "id": incident.pk,
            "site": incident.site_name,
            "address": incident.site.address if incident.site_id else "",
            "type": incident.incident_type,
            "zone": incident.zone_name,
            "lat": incident.lat,
            "lng": incident.lng,
            "severity": incident.severity,
            "spreading": incident.spreading,
            "minutes_since": max(0, int((now - incident.created_at).total_seconds() // 60)),
            "source": incident.source,
            "hazards": hazards,
            "badges": sorted({h["hazard_class"] for h in hazards}),
            "teams": [team.name for team in incident.teams.all()],
            "updates": updates,
            "created_at": timezone.localtime(incident.created_at),
            "exits": incident.exits,
            "floor_plan_url": _floor_plan_url(incident.site) if incident.site_id else "",
            "floor_plan_is_pdf": bool(incident.site_id and incident.site.floor_plan
                                      and incident.site.floor_plan.name.lower().endswith(".pdf")),
            "distance_km": distance_km(incident.station.lat, incident.station.lng, incident.lat, incident.lng),
        })
    return sorted(result, key=lambda item: (SEVERITY_ORDER[item["severity"]], item["distance_km"]))


def incident_updates(station_id, user):
    """Return only the latest messages and read receipts for active station incidents."""
    recent_updates = IncidentUpdate.objects.select_related("author").prefetch_related("acknowledgements")
    incidents_for_station = Incident.objects.filter(
        station_id=station_id,
        status=Incident.Status.ACTIVE,
    ).prefetch_related(Prefetch("updates", queryset=recent_updates, to_attr="recent_updates"))
    result = []
    for incident in incidents_for_station:
        updates = []
        for update in incident.recent_updates[:5]:
            acknowledgements = list(update.acknowledgements.all())
            updates.append({
                "id": update.pk,
                "author": update.author.get_full_name() or update.author.get_username(),
                "message": update.message,
                "created_at": timezone.localtime(update.created_at).isoformat(),
                "acknowledged": any(ack.user_id == user.pk for ack in acknowledgements),
                "ack_count": len(acknowledgements),
            })
        result.append({"incident_id": incident.pk, "updates": updates})
    return result


def teams(station_id=None):
    query = ResponseTeam.objects.select_related("incident", "station").order_by("name")
    if station_id is not None:
        query = query.filter(station_id=station_id)
    return [
        {"id": team.pk, "name": team.name, "members": team.members, "incident": team.incident_id,
         "status": "Assigned" if team.incident_id else "Available"}
        for team in query
    ]


def incident_log(station_id=None, search=""):
    query = Incident.objects.select_related("station").prefetch_related("audit_events", "teams")
    if station_id is not None:
        query = query.filter(station_id=station_id)
    if search:
        query = query.filter(
            Q(site_name__icontains=search)
            | Q(zone_name__icontains=search)
            | Q(incident_type__icontains=search)
            | Q(source__icontains=search)
            | Q(closeout_outcome__icontains=search)
            | Q(closeout_summary__icontains=search)
            | Q(after_action_notes__icontains=search)
        )
    result = []
    for incident in query.order_by("-created_at"):
        events = list(incident.audit_events.order_by("created_at"))
        timeline = [
            (
                timezone.localtime(event.created_at).strftime("%H:%M:%S"),
                event.details.get("label", event.action.replace("_", " ").title()),
                event.details.get("description", event.to_status or event.from_status),
            )
            for event in events
        ]
        close_event = next((event for event in reversed(events) if event.action == "incident_closed"), None)
        team_names = [team.name for team in incident.teams.all()]
        if not team_names and close_event:
            team_names = close_event.details.get("teams", [])
        duration_end = incident.closed_at or timezone.now()
        elapsed_seconds = max(0, int((duration_end - incident.created_at).total_seconds()))
        result.append({
            "id": incident.pk,
            "site": incident.site_name,
            "zone": incident.zone_name,
            "status": incident.get_status_display(),
            "severity": incident.severity,
            "teams": ", ".join(team_names),
            "timeline": timeline,
            "outcome": incident.get_closeout_outcome_display() if incident.closeout_outcome else "",
            "summary": incident.closeout_summary,
            "after_action_notes": incident.after_action_notes,
            "closed_by": incident.closed_by.get_full_name() if incident.closed_by_id else "",
            "elapsed_minutes": elapsed_seconds // 60,
        })
    return result


def recent_dispatch_activity(station_id):
    events = (
        AuditEvent.objects.filter(incident__station_id=station_id)
        .select_related("incident", "actor")
        .order_by("-created_at")[:8]
    )
    return [
        {
            "time": timezone.localtime(event.created_at).strftime("%H:%M"),
            "text": event.details.get("description") or event.details.get("label") or event.action.replace("_", " ").title(),
        }
        for event in events
    ]


def _add_bar_widths(rows):
    top = max((row["value"] for row in rows), default=0) or 1
    for row in rows:
        row["pct"] = round(row["value"] * 100 / top)
    return rows


def station_analytics(station_id=None):
    cutoff = timezone.now() - timedelta(days=30)
    query = Incident.objects.filter(created_at__gte=cutoff)
    if station_id is not None:
        query = query.filter(station_id=station_id)
    total = query.count()
    hazards = list(
        Hazard.objects.filter(site__incidents__in=query)
        .values("hazard_class__name").annotate(value=Count("id", distinct=True)).order_by("-value")
    )
    by_hazard = [{"label": row["hazard_class__name"], "value": row["value"]} for row in hazards]
    by_hour = []
    for lower in range(0, 24, 6):
        upper = lower + 6
        count = sum(1 for incident in query if lower <= timezone.localtime(incident.created_at).hour < upper)
        by_hour.append({"label": f"{lower:02d}–{upper:02d}", "value": count})
    dispatch_times = [
        (item.created_at - item.alert.detected_at).total_seconds()
        for item in query.select_related("alert") if item.alert_id
    ]
    incident_created = {item.pk: item.created_at for item in query.only("pk", "created_at")}
    assignment_times = {}
    for event in AuditEvent.objects.filter(
        incident_id__in=incident_created, action="team_assigned",
    ).order_by("created_at"):
        if event.incident_id not in assignment_times:
            assignment_times[event.incident_id] = max(
                0, (event.created_at - incident_created[event.incident_id]).total_seconds(),
            )
    return {
        "escalations": total,
        "median_to_dispatch": f"{int(median(dispatch_times)) if dispatch_times else 0} s",
        "median_assign": f"{int(median(assignment_times.values()))} s" if assignment_times else "—",
        "with_hazard_profile": "100%" if total and query.filter(hazards__isnull=False).exists() else "0%",
        "by_hazard": _add_bar_widths(by_hazard),
        "by_hour": _add_bar_widths(by_hour),
    }


def pending_verifications():
    """Pending requests for the admin panel, each with its submitted info and documents.

    "info" and "documents" fill the dropdown the admin opens to check a request
    before approving it (see verification_documents.py).
    """
    return [
        {
            "id": request.pk,
            "kind": request.kind,
            "name": request.name,
            "detail": request.detail,
            "submitted": timezone.localtime(request.submitted_at).strftime("%d %b, %H:%M"),
            "info": verification_documents.submitted_information(request),
            "documents": verification_documents.documents_for(request),
        }
        for request in verification_documents.pending_requests()
    ]


def users():
    from django.contrib.auth import get_user_model

    result = []
    user_rows = list(get_user_model().objects.prefetch_related("groups", "fire_safety_sites").order_by("username"))
    user_ids = [user.pk for user in user_rows]
    pending_setups = {}
    for setup in AccountSetup.objects.filter(
        user_id__in=user_ids, accepted_at__isnull=True, expires_at__gt=timezone.now(),
    ).order_by("-created_at"):
        pending_setups.setdefault(setup.user_id, setup)
    document_user_ids = set(
        OwnerProfile.objects.filter(user_id__in=user_ids)
        .exclude(verification_document="")
        .values_list("user_id", flat=True)
    )
    document_user_ids.update(
        AccountSetup.objects.filter(
            user_id__in=user_ids, accepted_at__isnull=True, expires_at__gt=timezone.now(),
        ).exclude(verification_document="").values_list("user_id", flat=True)
    )
    station_by_user = {}
    for user_id, station_id in StationMembership.objects.filter(user_id__in=user_ids).order_by("id").values_list("user_id", "station_id"):
        station_by_user.setdefault(user_id, station_id)
    guard_site_by_user = {}
    for user_id, site_id in SiteMembership.objects.filter(
        user_id__in=user_ids, role=SiteMembership.Role.GUARD,
    ).order_by("id").values_list("user_id", "site_id"):
        guard_site_by_user.setdefault(user_id, site_id)
    for user in user_rows:
        group_names = [group.name for group in user.groups.all()]
        setup = pending_setups.get(user.pk)
        role = "Platform admin" if user.is_superuser else (
            setup.role if setup else next((name for name in ROLE_NAMES if name in group_names), "—")
        )
        owned_sites = [site.name for site in user.fire_safety_sites.all()]
        site_label = f"{len(owned_sites)} sites" if len(owned_sites) > 1 else (owned_sites[0] if owned_sites else "—")
        result.append({
            "id": user.pk,
            "name": user.get_full_name() or user.email or user.get_username(),
            "email": user.email,
            "role": role,
            "site": site_label,
            "active": user.is_active,
            "pending_setup": bool(setup),
            "has_document": user.pk in document_user_ids,
            "station_id": station_by_user.get(user.pk),
            "guard_site_id": guard_site_by_user.get(user.pk),
        })
    return result


def roles():
    return ROLE_NAMES


def hazard_classes():
    return [
        {
            "name": item.name,
            "examples": item.examples,
            "note": item.note,
            "materials": item.material_count,
        }
        for item in HazardClass.objects.filter(active=True).annotate(material_count=Count("materials"))
    ]


def model_versions():
    result = _dataset("model_versions")
    targets = model_targets()
    for version in result:
        version["meets_target"] = version["recall"] >= targets["recall"] and version["precision"] >= targets["precision"]
    return result


def model_targets():
    return _dataset("model_targets")


def platform_analytics():
    cutoff = timezone.now() - timedelta(days=30)
    alerts30 = Alert.objects.filter(detected_at__gte=cutoff)
    count = alerts30.count()
    filtered = alerts30.filter(status__in=(Alert.Status.FALSE_ALARM, Alert.Status.MONITORING, Alert.Status.CANCELLED)).count()
    decisions = AuditEvent.objects.filter(action__in=("confirm", "monitor", "false_alarm"), created_at__gte=cutoff)
    verification_seconds = [
        (event.created_at - event.alert.detected_at).total_seconds()
        for event in decisions.select_related("alert") if event.alert_id
    ]
    outcomes = [
        {"label": "False alarm (operator)", "value": alerts30.filter(status=Alert.Status.FALSE_ALARM).count()},
        {"label": "Monitor only", "value": alerts30.filter(status=Alert.Status.MONITORING).count()},
        {"label": "Cancelled by guard", "value": alerts30.filter(status=Alert.Status.CANCELLED).count()},
        {"label": "Sent to fire station", "value": alerts30.filter(
            status__in=(Alert.Status.ESCALATED, Alert.Status.CLOSED),
        ).count()},
    ]
    _add_bar_widths(outcomes)
    return {
        "sites_live": Site.objects.filter(verification_status=Site.VerificationStatus.APPROVED).count(),
        "cameras_online": f"{Device.objects.filter(kind=Device.Kind.CAMERA, online=True).count()} / {Device.objects.filter(kind=Device.Kind.CAMERA).count()}",
        "sensors_online": f"{Device.objects.filter(kind=Device.Kind.HEAT_SENSOR, online=True).count()} / {Device.objects.filter(kind=Device.Kind.HEAT_SENSOR).count()}",
        "stations": FireStation.objects.count(),
        "alerts_30d": count,
        "false_filtered": f"{round(filtered * 100 / count) if count else 0}%",
        "median_verify": f"{int(median(verification_seconds)) if verification_seconds else 0} s",
        "outcomes": outcomes,
    }


def landing():
    return {
        "stats": _dataset("problem_stats"),
        "steps": _dataset("steps"),
        "hierarchy": _dataset("hierarchy"),
        "plans": _dataset("plans"),
        "team": _dataset("project_team"),
        "school_estimate": sites()[0]["estimate"]["total"],
    }
