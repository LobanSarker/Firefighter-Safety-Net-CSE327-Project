"""Public pages.

    home             /                     the project's landing page
    set_language     /language/<lang>/     EN / বাংলা switch (stores a cookie, then goes back)
    service_worker   /service-worker.js    lets the dashboards keep working offline
"""
from pathlib import Path

from django.http import FileResponse
from django.shortcuts import redirect, render

from ..core.http import safe_next_url
from ..translations import LANGUAGES
from . import queries

SERVICE_WORKER = Path(__file__).resolve().parent.parent / "static" / "dashboards" / "js" / "service-worker.js"
ONE_YEAR_SECONDS = 365 * 24 * 60 * 60


def home(request):
    return render(request, "dashboards/home.html", queries.landing())


def set_language(request, lang):
    response = redirect(safe_next_url(request, request.GET.get("next", "/")) or "/")
    if lang in LANGUAGES:
        response.set_cookie("lang", lang, max_age=ONE_YEAR_SECONDS, samesite="Lax")
    return response


def service_worker(request):
    """Serve the offline worker from the site root so it may control every page."""
    response = FileResponse(open(SERVICE_WORKER, "rb"), content_type="application/javascript")
    response["Service-Worker-Allowed"] = "/"
    response["Cache-Control"] = "no-cache"
    return response
