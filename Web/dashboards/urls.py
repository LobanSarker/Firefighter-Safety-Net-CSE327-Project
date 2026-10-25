from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = "dashboards"

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="dashboards:login", permanent=False)),
    path("login/", views.login_view, name="login"),
    path("language/<str:lang>/", views.set_language, name="set_language"),   # EN / বাংলা switch
    path("control-room/", views.control_room, name="control_room"),
    path("dispatch/", views.dispatch, name="dispatch"),
    path("owner/", views.owner_sites, name="owner_sites"),
    path("owner/sites/<int:site_id>/", views.owner_site_detail, name="owner_site_detail"),
    path("admin-panel/", views.admin_panel, name="admin_panel"),
]
