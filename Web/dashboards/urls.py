from django.urls import path

from . import views

app_name = "dashboards"

urlpatterns = [
    path("service-worker.js", views.service_worker, name="service_worker"),
    # Public pages
    path("", views.home, name="home"),
    path("login/", views.login_view, name="login"),
    path("signup/owner/", views.owner_signup, name="owner_signup"),
    path("account/setup/<str:token>/", views.complete_account_setup, name="complete_account_setup"),
    path("logout/", views.logout_view, name="logout"),
    path("language/<str:lang>/", views.set_language, name="set_language"),   # EN / বাংলা switch

    # Safety Control Room (duty operator)
    path("control-room/", views.control_room, name="control_room"),
    path("guard/", views.guard_dashboard, name="guard_dashboard"),
    path("control-room/monitoring/", views.operator_monitoring, name="operator_monitoring"),
    path("station/monitoring/", views.officer_monitoring, name="officer_monitoring"),
    path("monitoring/sites/<int:site_id>/sensor-readings/", views.api_any_site_sensor_readings, name="api_any_site_sensor_readings"),
    path("guard/monitoring/", views.guard_monitoring, name="guard_monitoring"),
    path("guard/sites/<int:site_id>/sensor-readings/", views.api_guard_sensor_readings, name="api_guard_sensor_readings"),
    path("firefighter/monitoring/", views.firefighter_monitoring, name="firefighter_monitoring"),
    path("firefighter/sites/<int:site_id>/sensor-readings/", views.api_firefighter_sensor_readings, name="api_firefighter_sensor_readings"),

    # Fire station officer
    path("dispatch/", views.dispatch, name="dispatch"),
    path("dispatch/log/", views.incident_log, name="incident_log"),
    path("dispatch/invite-firefighter/", views.invite_firefighter, name="invite_firefighter"),
    path("dispatch/incidents/<int:incident_id>/updates/", views.post_incident_update, name="post_incident_update"),
    path("dispatch/incidents/<int:incident_id>/close/", views.close_incident_view, name="close_incident"),
    path("dispatch/updates/<int:update_id>/acknowledge/", views.acknowledge_incident_update, name="acknowledge_incident_update"),
    path("dispatch/stations/<int:station_id>/updates/", views.api_dispatch_incident_updates, name="api_dispatch_incident_updates"),

    # Owner / manager
    path("owner/", views.owner_sites, name="owner_sites"),
    path("owner/sites/new/", views.owner_add_site, name="owner_add_site"),
    path("owner/sites/<int:site_id>/", views.owner_site_detail, name="owner_site_detail"),
    path("owner/sites/<int:site_id>/invite-guard/", views.invite_site_guard, name="invite_site_guard"),
    path("owner/sites/<int:site_id>/camera-stream/", views.configure_camera_stream, name="configure_camera_stream"),
    path("owner/sites/<int:site_id>/maintenance/", views.log_device_maintenance, name="log_device_maintenance"),
    path("owner/sites/<int:site_id>/sensor-readings/", views.api_site_sensor_readings, name="api_site_sensor_readings"),

    # Platform admin
    path("admin-panel/", views.admin_panel, name="admin_panel"),
    path("admin-panel/users/invite/", views.invite_user, name="invite_user"),
    path("admin-panel/users/<int:user_id>/owner-document/", views.owner_document_download, name="owner_document_download"),
    path(
        "admin-panel/verifications/<int:verification_id>/documents/<slug:slug>/",
        views.verification_document,
        name="verification_document",
    ),

    # Authenticated write endpoints.
    path("api/sites/", views.api_create_site, name="api_create_site"),
    path("api/sites/<int:site_id>/hazards/", views.api_add_hazard, name="api_add_hazard"),
    path("api/sites/<int:site_id>/reviewed/", views.api_mark_reviewed, name="api_mark_reviewed"),
    path("api/alerts/<int:alert_id>/actions/", views.api_alert_action, name="api_alert_action"),
    path("api/incidents/<int:incident_id>/teams/", views.api_assign_teams, name="api_assign_teams"),
    path("api/incident-updates/<int:update_id>/acknowledge/", views.api_acknowledge_incident_update, name="api_acknowledge_incident_update"),
    path("api/verifications/<int:verification_id>/decision/", views.api_review_verification, name="api_review_verification"),
    path("api/users/<int:user_id>/role/", views.api_change_user_role, name="api_change_user_role"),
]
