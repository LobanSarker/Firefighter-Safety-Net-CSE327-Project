"""Every URL of the website, grouped by feature folder.

Each line points to the function that handles the URL. To find the code behind a
page: look up its URL here, then open <feature>/views.py (pages) or <feature>/api.py
(JSON for the browser scripts). The `name=` values are used by templates and scripts,
so keep them unchanged.
"""
from django.urls import path

from .accounts import api as accounts_api, views as accounts
from .admin_panel import api as admin_api, views as admin_panel
from .alerts import api as alerts_api, views as alerts
from .chat import api as chat_api, views as chat
from .devices import api as devices_api
from .incidents import api as incidents_api, views as incidents
from .mobile import api as mobile_api
from .monitoring import api as monitoring_api, views as monitoring
from .public import views as public
from .sites import api as sites_api, views as sites

app_name = "dashboards"

urlpatterns = [
    # public/ - no sign-in needed
    path("", public.home, name="home"),
    path("language/<str:lang>/", public.set_language, name="set_language"),   # EN / বাংলা switch
    path("service-worker.js", public.service_worker, name="service_worker"),

    # accounts/ - sign-in, sign-up and creating accounts
    path("login/", accounts.login_view, name="login"),
    path("logout/", accounts.logout_view, name="logout"),
    path("signup/owner/", accounts.owner_signup, name="owner_signup"),
    path("admin-panel/users/new/", accounts.create_user, name="create_user"),
    path("dispatch/firefighters/new/", accounts.add_firefighter, name="add_firefighter"),
    path("owner/sites/<int:site_id>/guards/new/", accounts.add_site_guard, name="add_site_guard"),
    path("api/users/<int:user_id>/role/", accounts_api.change_user_role, name="api_change_user_role"),

    # alerts/ - control room (duty operator) and guard countdowns
    path("control-room/", alerts.control_room, name="control_room"),
    path("guard/", alerts.guard_dashboard, name="guard_dashboard"),
    path("api/alerts/<int:alert_id>/actions/", alerts_api.alert_action, name="api_alert_action"),

    # sites/ - guard posts: the duty operator decides which guard watches which location
    path("control-room/guards/", sites.guard_posts, name="guard_posts"),
    path("control-room/guards/sites/<int:site_id>/post/", sites.post_guard, name="post_guard"),
    path("control-room/guards/sites/<int:site_id>/remove/<int:user_id>/", sites.remove_guard_post, name="remove_guard_post"),

    # chat/ - guards and owners talk with the station officers of their nearest fire station
    path("messages/", chat.messages_page, name="messages"),
    path("messages/sites/<int:site_id>/send/", chat.send_message, name="send_message"),
    path("api/chat/sites/<int:site_id>/messages/", chat_api.site_messages, name="api_chat_messages"),

    # incidents/ - fire station dispatch board and incident log
    path("dispatch/", incidents.dispatch, name="dispatch"),
    path("dispatch/log/", incidents.incident_log, name="incident_log"),
    path("dispatch/incidents/<int:incident_id>/updates/", incidents.post_incident_update, name="post_incident_update"),
    path("dispatch/incidents/<int:incident_id>/close/", incidents.close_incident_view, name="close_incident"),
    path("dispatch/updates/<int:update_id>/acknowledge/", incidents.acknowledge_incident_update, name="acknowledge_incident_update"),
    path("dispatch/stations/<int:station_id>/updates/", incidents_api.update_feed, name="api_dispatch_incident_updates"),
    path("api/incidents/<int:incident_id>/teams/", incidents_api.assign_teams, name="api_assign_teams"),
    path("api/incidents/<int:incident_id>/updates/", incidents_api.post_update, name="api_post_incident_update"),
    path("api/incidents/<int:incident_id>/close/", incidents_api.close, name="api_close_incident"),
    path("api/incident-updates/<int:update_id>/acknowledge/", incidents_api.acknowledge_update, name="api_acknowledge_incident_update"),

    # sites/ - owner / manager pages (device forms use devices/ behind the scenes)
    path("owner/", sites.owner_sites, name="owner_sites"),
    path("owner/sites/new/", sites.owner_add_site, name="owner_add_site"),
    path("owner/sites/<int:site_id>/", sites.owner_site_detail, name="owner_site_detail"),
    path("owner/sites/<int:site_id>/camera-stream/", sites.configure_camera_stream, name="configure_camera_stream"),
    path("owner/sites/<int:site_id>/maintenance/", sites.log_device_maintenance, name="log_device_maintenance"),
    path("sites/<int:site_id>/floor-plan/", sites.site_floor_plan, name="site_floor_plan"),
    path("api/sites/", sites_api.create_site, name="api_create_site"),
    path("api/sites/<int:site_id>/hazards/", sites_api.add_hazard, name="api_add_hazard"),
    path("api/sites/<int:site_id>/reviewed/", sites_api.mark_reviewed, name="api_mark_reviewed"),

    # monitoring/ - camera screens and their live online/offline status
    path("guard/monitoring/", monitoring.guard_monitoring, name="guard_monitoring"),
    path("control-room/monitoring/", monitoring.operator_monitoring, name="operator_monitoring"),
    path("station/monitoring/", monitoring.officer_monitoring, name="officer_monitoring"),
    path("firefighter/monitoring/", monitoring.firefighter_monitoring, name="firefighter_monitoring"),
    path("owner/sites/<int:site_id>/device-status/", monitoring_api.owner_site_readings, name="api_site_device_status"),
    path("guard/sites/<int:site_id>/device-status/", monitoring_api.guard_site_readings, name="api_guard_device_status"),
    path("monitoring/sites/<int:site_id>/device-status/", monitoring_api.any_site_readings, name="api_any_site_device_status"),
    path("firefighter/sites/<int:site_id>/device-status/", monitoring_api.firefighter_site_readings, name="api_firefighter_device_status"),
    # devices/ - live pictures from cameras that upload them (ESP32-CAM)
    path("api/devices/<str:identifier>/frame/", devices_api.upload_frame, name="api_camera_upload_frame"),
    path("api/camera-frames/<str:token>/latest.jpg", devices_api.view_frame, name="camera_frame"),
    path("api/camera-frames/<str:token>/ai.json", devices_api.view_ai_status, name="camera_ai_status"),

    # admin_panel/ - platform admin
    path("admin-panel/", admin_panel.admin_panel, name="admin_panel"),
    path("admin-panel/users/<int:user_id>/owner-document/", admin_panel.owner_document_download, name="owner_document_download"),
    path(
        "admin-panel/verifications/<int:verification_id>/documents/<slug:slug>/",
        admin_panel.verification_document,
        name="verification_document",
    ),
    path("api/verifications/<int:verification_id>/decision/", admin_api.review_verification, name="api_review_verification"),

    # mobile/ - the Flutter app (token sign-in); its buttons use the api/ URLs above
    path("api/v1/auth/login/", mobile_api.login, name="api_mobile_login"),
    path("api/v1/auth/logout/", mobile_api.logout, name="api_mobile_logout"),
    path("api/v1/state/", mobile_api.state, name="api_mobile_state"),
    path("api/v1/tasks/process-deadlines/", mobile_api.process_deadlines, name="api_process_deadlines"),
]
