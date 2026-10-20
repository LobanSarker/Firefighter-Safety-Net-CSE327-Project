"""Root URL configuration for Firefighter Safety Net."""
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("django-admin/", admin.site.urls),  # Django's built-in admin (for the backend team)
    path("", include("dashboards.urls")),     # Frontend dashboards
]
