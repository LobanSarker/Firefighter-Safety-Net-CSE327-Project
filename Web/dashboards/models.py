"""Persistent domain schema for dashboard workflows and demonstration records.

Operational state is relational. DemoDataset is reserved for presentation and
configuration values that do not represent live business state.
"""
from pathlib import Path
import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


def private_owner_document_path(instance, filename):
    """Store sensitive owner documents under an opaque, non-public filename."""
    suffix = Path(filename).suffix.lower()
    return f"private/owner-verification/{instance.user_id}/{uuid.uuid4().hex}{suffix}"


class DemoDataset(models.Model):
    """Seeded presentation/configuration data that is not operational state."""

    key = models.SlugField(max_length=80, unique=True)
    payload = models.JSONField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("key",)

    def __str__(self):
        return self.key


class Site(models.Model):
    """A monitored premises, its owner, risk zones, devices, and current alert state."""

    class Status(models.TextChoices):
        NORMAL = "normal", "All normal"
        REVIEW = "review", "Control room checking"
        GUARD = "guard", "Guard checking"
        ESCALATED = "escalated", "Incident open at station"

    class VerificationStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    demo_key = models.CharField(max_length=100, unique=True, null=True, blank=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="fire_safety_sites",
    )
    guard_users = models.ManyToManyField(
        settings.AUTH_USER_MODEL, through="SiteMembership", related_name="guarded_sites", blank=True,
    )
    name = models.CharField(max_length=160)
    site_type = models.CharField(max_length=80)
    camera_setup = models.CharField(max_length=8, choices=(("kit", "Camera kit"), ("own", "Own cameras")), default="kit")
    address = models.CharField(max_length=255)
    lat = models.FloatField(validators=[MinValueValidator(-90), MaxValueValidator(90)])
    lng = models.FloatField(validators=[MinValueValidator(-180), MaxValueValidator(180)])
    guard_post = models.CharField(max_length=160, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.NORMAL)
    verification_status = models.CharField(
        max_length=16, choices=VerificationStatus.choices, default=VerificationStatus.PENDING,
    )
    hazards_reviewed = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.CheckConstraint(
                condition=models.Q(lat__gte=-90, lat__lte=90, lng__gte=-180, lng__lte=180),
                name="site_coordinates_in_range",
            ),
        ]

    def __str__(self):
        return self.name


class SiteMembership(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "Owner / manager"
        GUARD = "guard", "Security guard"

    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="site_memberships")
    role = models.CharField(max_length=12, choices=Role.choices)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("site", "user", "role"), name="unique_site_membership_role")]


class Zone(models.Model):
    """A site area with 1–3 risk scores and its latest illustrative sensor reading."""

    demo_key = models.CharField(max_length=140, unique=True, null=True, blank=True)
    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name="zones")
    name = models.CharField(max_length=160)
    ignition = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(3)])
    fuel = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(3)])
    people = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(3)])
    value = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(3)])
    temperature = models.FloatField(null=True, blank=True)
    offline = models.BooleanField(default=False)
    simulated = models.BooleanField(default=False)

    class Meta:
        ordering = ("site_id", "id")
        constraints = [
            models.UniqueConstraint(fields=("site", "name"), name="unique_zone_name_per_site"),
            models.CheckConstraint(
                condition=models.Q(
                    ignition__gte=1, ignition__lte=3, fuel__gte=1, fuel__lte=3,
                    people__gte=1, people__lte=3, value__gte=1, value__lte=3,
                ),
                name="zone_risk_scores_in_range",
            ),
        ]

    def __str__(self):
        return f"{self.site.name} · {self.name}"


class Device(models.Model):
    """A logical camera, heat sensor, or guard box; telemetry integration is separate."""

    class Kind(models.TextChoices):
        CAMERA = "camera", "Camera"
        HEAT_SENSOR = "heat_sensor", "Heat sensor"
        GUARD_BOX = "guard_box", "Guard box"

    class StreamType(models.TextChoices):
        MJPEG = "mjpeg", "MJPEG image stream"
        BROWSER_VIDEO = "video", "Browser-compatible video"

    demo_key = models.CharField(max_length=140, unique=True, null=True, blank=True)
    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name="devices")
    zone = models.ForeignKey(Zone, null=True, blank=True, on_delete=models.SET_NULL, related_name="devices")
    identifier = models.CharField(max_length=80, unique=True)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    stream_url = models.URLField(max_length=1000, blank=True)
    stream_type = models.CharField(max_length=12, choices=StreamType.choices, default=StreamType.MJPEG)
    online = models.BooleanField(default=True)
    last_seen = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("identifier",)

    def __str__(self):
        return self.identifier


class DeviceMaintenance(models.Model):
    """A dated inspection or repair record for a site's camera or sensor."""

    class Kind(models.TextChoices):
        INSPECTION = "inspection", "Inspection"
        CLEANING = "cleaning", "Cleaning"
        REPAIR = "repair", "Repair"
        REPLACEMENT = "replacement", "Replacement"

    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="maintenance_records")
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="device_maintenance_records",
    )
    kind = models.CharField(max_length=16, choices=Kind.choices)
    notes = models.CharField(max_length=1000, blank=True)
    performed_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ("-performed_at", "-id")

    def __str__(self):
        return f"{self.device.identifier} · {self.get_kind_display()}"


class HazardClass(models.Model):
    """The selectable catalogue of hazard categories."""

    name = models.CharField(max_length=80, unique=True)
    examples = models.CharField(max_length=255, blank=True)
    note = models.CharField(max_length=255, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class Hazard(models.Model):
    """A current hazardous-material record attached to a site and zone."""

    demo_key = models.CharField(max_length=140, unique=True, null=True, blank=True)
    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name="hazards")
    zone = models.ForeignKey(Zone, null=True, blank=True, on_delete=models.SET_NULL, related_name="hazards")
    material = models.CharField(max_length=120)
    hazard_class = models.ForeignKey(HazardClass, on_delete=models.PROTECT, related_name="materials")
    quantity = models.CharField(max_length=80)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("material",)

    def __str__(self):
        return f"{self.material} · {self.site.name}"


class FireStation(models.Model):
    """A response station and its dispatch teams."""

    demo_key = models.CharField(max_length=100, unique=True, null=True, blank=True)
    name = models.CharField(max_length=160)
    code = models.CharField(max_length=40, unique=True)
    lat = models.FloatField(validators=[MinValueValidator(-90), MaxValueValidator(90)])
    lng = models.FloatField(validators=[MinValueValidator(-180), MaxValueValidator(180)])
    users = models.ManyToManyField(settings.AUTH_USER_MODEL, through="StationMembership", related_name="fire_stations")

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return f"{self.name} ({self.code})"


class StationMembership(models.Model):
    class Role(models.TextChoices):
        OFFICER = "station_officer", "Station officer"
        FIREFIGHTER = "firefighter", "Firefighter"

    station = models.ForeignKey(FireStation, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="station_memberships")
    role = models.CharField(max_length=24, choices=Role.choices)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("station", "user"), name="unique_station_membership")]


class Incident(models.Model):
    """A durable station-side response case opened from an escalated alert."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        CLOSED = "closed", "Closed"

    class Outcome(models.TextChoices):
        CONTAINED = "contained", "Contained"
        RESOLVED = "resolved", "Resolved"
        NO_FIRE = "no_fire", "No fire found"
        TRANSFERRED = "transferred", "Transferred"
        OTHER = "other", "Other"

    demo_key = models.CharField(max_length=100, unique=True, null=True, blank=True)
    alert = models.OneToOneField("Alert", null=True, blank=True, on_delete=models.SET_NULL, related_name="incident")
    site = models.ForeignKey(Site, null=True, blank=True, on_delete=models.SET_NULL, related_name="incidents")
    station = models.ForeignKey(FireStation, on_delete=models.PROTECT, related_name="incidents")
    site_name = models.CharField(max_length=160)
    incident_type = models.CharField(max_length=80)
    zone_name = models.CharField(max_length=160)
    lat = models.FloatField(validators=[MinValueValidator(-90), MaxValueValidator(90)])
    lng = models.FloatField(validators=[MinValueValidator(-180), MaxValueValidator(180)])
    severity = models.CharField(max_length=12, choices=(("High", "High"), ("Medium", "Medium"), ("Low", "Low")))
    spreading = models.BooleanField(default=False)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    source = models.CharField(max_length=160)
    exits = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)
    closeout_outcome = models.CharField(max_length=16, choices=Outcome.choices, blank=True)
    closeout_summary = models.TextField(blank=True)
    after_action_notes = models.TextField(blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="closed_fire_incidents",
    )

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(
                condition=models.Q(lat__gte=-90, lat__lte=90, lng__gte=-180, lng__lte=180),
                name="incident_coordinates_in_range",
            ),
        ]

    def __str__(self):
        return f"{self.site_name} · {self.zone_name}"


class IncidentUpdate(models.Model):
    """A timestamped, incident-scoped message shared by station members."""

    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="updates")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="incident_updates")
    message = models.CharField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at", "-id")

    def __str__(self):
        return f"Update for incident {self.incident_id} by {self.author}"


class IncidentUpdateAcknowledgement(models.Model):
    """A read receipt for an incident update, unique per responder and update."""

    update = models.ForeignKey(IncidentUpdate, on_delete=models.CASCADE, related_name="acknowledgements")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="incident_update_acknowledgements")
    acknowledged_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("acknowledged_at",)
        constraints = [
            models.UniqueConstraint(fields=("update", "user"), name="unique_incident_update_ack"),
        ]


class Alert(models.Model):
    """A detection progressing through operator review and the guard countdown."""

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for operator"
        GUARD = "guard", "Guard countdown"
        MONITORING = "monitoring", "Monitoring"
        FALSE_ALARM = "false_alarm", "False alarm"
        CANCELLED = "cancelled", "Cancelled by guard"
        ESCALATED = "escalated", "Incident open at station"
        CLOSED = "closed", "Incident closed"

    demo_key = models.CharField(max_length=100, unique=True, null=True, blank=True)
    site = models.ForeignKey(Site, null=True, blank=True, on_delete=models.SET_NULL, related_name="alerts")
    site_name = models.CharField(max_length=160)
    zone_name = models.CharField(max_length=160)
    detection = models.CharField(max_length=24, choices=(
        ("camera_heat", "Camera + heat"), ("heat_only", "Heat only"), ("camera_only", "Camera only"),
    ))
    confidence = models.FloatField(null=True, blank=True, validators=[MinValueValidator(0), MaxValueValidator(1)])
    temperature = models.FloatField(null=True, blank=True)
    temp_trend = models.CharField(max_length=80, blank=True)
    severity = models.CharField(max_length=12, choices=(("High", "High"), ("Medium", "Medium"), ("Low", "Low")))
    spreading = models.BooleanField(default=False)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    detected_at = models.DateTimeField(default=timezone.now)
    verification_deadline = models.DateTimeField(null=True, blank=True)
    guard_deadline = models.DateTimeField(null=True, blank=True)
    camera = models.CharField(max_length=80, blank=True)
    nearest_camera = models.CharField(max_length=160, blank=True)
    verdict_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="alert_verdicts")
    verdict_label = models.CharField(max_length=100, blank=True)
    note = models.CharField(max_length=255, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-detected_at",)
        indexes = [
            models.Index(fields=("status", "guard_deadline"), name="alert_guard_deadline_idx"),
            models.Index(fields=("status", "detection", "verification_deadline"), name="alert_verify_deadline_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(confidence__isnull=True)
                    | models.Q(confidence__gte=0, confidence__lte=1)
                ),
                name="alert_confidence_in_range",
            ),
        ]

    def __str__(self):
        return f"{self.site_name} · {self.zone_name} · {self.get_status_display()}"


class IncidentHazard(models.Model):
    """Incident-time snapshot so later hazard edits cannot rewrite an old briefing."""

    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="hazards")
    material = models.CharField(max_length=120)
    hazard_class = models.CharField(max_length=80)
    quantity = models.CharField(max_length=80)
    zone_name = models.CharField(max_length=160)


class ResponseTeam(models.Model):
    """A station team with at most one current incident assignment."""

    demo_key = models.CharField(max_length=100, unique=True, null=True, blank=True)
    station = models.ForeignKey(FireStation, on_delete=models.CASCADE, related_name="teams")
    name = models.CharField(max_length=80)
    members = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(50)])
    incident = models.ForeignKey(Incident, null=True, blank=True, on_delete=models.SET_NULL, related_name="teams")

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(fields=("station", "name"), name="unique_team_name_per_station"),
            models.CheckConstraint(
                condition=models.Q(members__gte=1, members__lte=50),
                name="team_member_count_in_range",
            ),
        ]

    def __str__(self):
        return f"{self.station.code} · {self.name}"


class SiteVerification(models.Model):
    """A premises or station verification request and its review decision."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    demo_key = models.CharField(max_length=100, unique=True, null=True, blank=True)
    site = models.ForeignKey(Site, null=True, blank=True, on_delete=models.CASCADE, related_name="verification_requests")
    kind = models.CharField(max_length=40)
    name = models.CharField(max_length=160)
    detail = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    submitted_at = models.DateTimeField(default=timezone.now)
    decided_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    review_note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ("submitted_at",)


class OwnerProfile(models.Model):
    """Optional business details and private supporting documents for an owner account."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="owner_profile")
    organization_name = models.CharField(max_length=160, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    verification_document = models.FileField(upload_to=private_owner_document_path, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Owner profile: {self.user.get_username()}"


class AuditEvent(models.Model):
    """Append-only event history for alert, verification, and dispatch changes."""

    demo_key = models.CharField(max_length=140, unique=True, null=True, blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    site = models.ForeignKey(Site, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_events")
    alert = models.ForeignKey(Alert, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_events")
    incident = models.ForeignKey(Incident, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_events")
    action = models.CharField(max_length=80)
    from_status = models.CharField(max_length=24, blank=True)
    to_status = models.CharField(max_length=24, blank=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ("-created_at",)


class ApiToken(models.Model):
    """A sign-in token for the mobile app (one per signed-in phone).

    The app sends it as "Authorization: Bearer <token>". Only a SHA-256 hash is stored,
    so a copy of the database cannot be used to sign in. See mobile/actions.py.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="api_tokens")
    key_hash = models.CharField(max_length=64, unique=True)
    device = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"App token for {self.user} ({self.device or 'unknown device'})"


class ChatMessage(models.Model):
    """One chat message between a site and the fire station that serves it.

    A conversation is "one site <-> its station": the site's guards and owners on one
    side, the station officers on the other. The station is the site's nearest station
    when the message is sent (see chat/queries.py). `side` remembers which side wrote it,
    so the chat still reads correctly if the author's role changes later.
    """

    class Side(models.TextChoices):
        SITE = "site", "Site (guard or owner)"
        STATION = "station", "Fire station"

    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name="chat_messages")
    station = models.ForeignKey(FireStation, on_delete=models.CASCADE, related_name="chat_messages")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="chat_messages",
    )
    side = models.CharField(max_length=8, choices=Side.choices)
    body = models.TextField(max_length=1000)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ("created_at", "pk")
        indexes = [models.Index(fields=("site", "station", "created_at"), name="chat_site_station_time")]

    def __str__(self):
        return f"{self.site} <-> {self.station}: {self.body[:40]}"
