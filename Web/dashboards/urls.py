from django.urls import path

from . import views

app_name = "dashboards"

urlpatterns = [
    # Public pages
    path("", views.home, name="home"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("language/<str:lang>/", views.set_language, name="set_language"),   # EN / বাংলা switch

    # Safety Control Room (duty operator)
    path("control-room/", views.control_room, name="control_room"),
    path("guard/", views.guard_dashboard, name="guard_dashboard"),

    # Fire station officer
    path("dispatch/", views.dispatch, name="dispatch"),
    path("dispatch/log/", views.incident_log, name="incident_log"),

    # Owner / manager
    path("owner/", views.owner_sites, name="owner_sites"),
    path("owner/sites/new/", views.owner_add_site, name="owner_add_site"),
    path("owner/sites/<int:site_id>/", views.owner_site_detail, name="owner_site_detail"),

    # Platform admin
    path("admin-panel/", views.admin_panel, name="admin_panel"),

    # Authenticated write endpoints.
    path("api/sites/", views.api_create_site, name="api_create_site"),
    path("api/sites/<int:site_id>/hazards/", views.api_add_hazard, name="api_add_hazard"),
    path("api/sites/<int:site_id>/reviewed/", views.api_mark_reviewed, name="api_mark_reviewed"),
    path("api/alerts/<int:alert_id>/actions/", views.api_alert_action, name="api_alert_action"),
    path("api/incidents/<int:incident_id>/teams/", views.api_assign_teams, name="api_assign_teams"),
    path("api/verifications/<int:verification_id>/decision/", views.api_review_verification, name="api_review_verification"),
    path("api/users/<int:user_id>/role/", views.api_change_user_role, name="api_change_user_role"),
]
