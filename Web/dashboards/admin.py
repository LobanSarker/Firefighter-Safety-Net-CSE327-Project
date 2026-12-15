from django.contrib import admin

from .models import (
    Alert,
    ApiToken,
    AuditEvent,
    ChatMessage,
    DemoDataset,
    Device,
    DeviceMaintenance,
    FireStation,
    Hazard,
    HazardClass,
    Incident,
    IncidentHazard,
    IncidentUpdate,
    IncidentUpdateAcknowledgement,
    ResponseTeam,
    Site,
    SiteMembership,
    SiteVerification,
    StationMembership,
    Zone,
)


class ZoneInline(admin.TabularInline):
    model = Zone
    extra = 0


class HazardInline(admin.TabularInline):
    model = Hazard
    extra = 0


@admin.register(Site)
class SiteAdmin(admin.ModelAdmin):
    list_display = ("name", "site_type", "owner", "verification_status", "status")
    list_filter = ("verification_status", "status", "site_type")
    search_fields = ("name", "address", "owner__username")
    inlines = (ZoneInline, HazardInline)


@admin.register(Alert)
class AlertAdmin(admin.ModelAdmin):
    list_display = ("id", "site_name", "zone_name", "severity", "status", "detected_at")
    list_filter = ("status", "severity", "detection")
    search_fields = ("site_name", "zone_name", "camera")
    readonly_fields = ("detected_at", "updated_at")


@admin.register(Incident)
class IncidentAdmin(admin.ModelAdmin):
    list_display = ("id", "site_name", "station", "severity", "status", "created_at")
    list_filter = ("status", "severity", "station")
    search_fields = ("site_name", "zone_name")
    inlines = ()


@admin.register(ResponseTeam)
class ResponseTeamAdmin(admin.ModelAdmin):
    list_display = ("name", "station", "members", "incident")
    list_filter = ("station",)


@admin.register(SiteVerification)
class SiteVerificationAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "status", "submitted_at", "reviewed_by")
    list_filter = ("kind", "status")
    search_fields = ("name", "detail")
    readonly_fields = ("submitted_at", "decided_at", "reviewed_by")


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "actor", "site", "alert", "incident")
    list_filter = ("action", "created_at")
    search_fields = ("action", "actor__username", "site__name", "alert__site_name")
    readonly_fields = ("demo_key", "actor", "site", "alert", "incident", "action", "from_status", "to_status", "details", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        # Audit history must not be editable or removable through the admin UI.
        return False


admin.site.register((
    DemoDataset, Device, DeviceMaintenance, FireStation, Hazard, HazardClass,
    IncidentHazard, IncidentUpdate, IncidentUpdateAcknowledgement, SiteMembership,
    StationMembership, Zone,
))


@admin.register(ApiToken)
class ApiTokenAdmin(admin.ModelAdmin):
    """Mobile app sign-ins. Deleting a row signs that phone out; the token itself is never shown."""

    list_display = ("user", "device", "created_at", "last_used_at", "expires_at")
    search_fields = ("user__username", "device")
    readonly_fields = ("user", "key_hash", "device", "created_at", "last_used_at", "expires_at")

    def has_add_permission(self, request):
        return False  # tokens are made only by signing in from the app


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    """Chat between sites and fire stations (read-only: messages are written in the chat)."""

    list_display = ("created_at", "site", "station", "side", "author")
    list_filter = ("side", "station")
    search_fields = ("body", "site__name", "author__username")
    readonly_fields = ("site", "station", "author", "side", "body", "created_at")

    def has_add_permission(self, request):
        return False
