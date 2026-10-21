from django.urls import path

from . import views

app_name = "dashboards"

urlpatterns = [
    # Public pages
    path("", views.home, name="home"),
    path("login/", views.login_view, name="login"),
    path("language/<str:lang>/", views.set_language, name="set_language"),   # EN / বাংলা switch

    # Safety Control Room (duty operator)
    path("control-room/", views.control_room, name="control_room"),

    # Fire station officer
    path("dispatch/", views.dispatch, name="dispatch"),
    path("dispatch/log/", views.incident_log, name="incident_log"),

    # Owner / manager
    path("owner/", views.owner_sites, name="owner_sites"),
    path("owner/sites/new/", views.owner_add_site, name="owner_add_site"),
    path("owner/sites/<int:site_id>/", views.owner_site_detail, name="owner_site_detail"),

    # Platform admin
    path("admin-panel/", views.admin_panel, name="admin_panel"),
]
