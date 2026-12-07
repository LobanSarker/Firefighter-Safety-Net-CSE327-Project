"""
Template context shared by every page (registered in settings.TEMPLATES).

language    reads the visitor's language choice (English or Bangla) from the "lang"
            cookie, which the EN / বাংলা switch sets (see views.set_language). Templates
            use `lang` for <html lang="..."> and the {% t %} tag; JavaScript gets its
            translated strings from `js_strings` (printed by partials/i18n_script.html).

navigation  numbers shown in the menu, e.g. how many alerts wait for a verdict.

assets      whether pages load Tailwind from the internet (settings.TAILWIND_CDN) or from
            the pre-built static/dashboards/css/tailwind.css (default; works offline).
"""
from django.conf import settings

from .models import Alert
from .translations import DEFAULT_LANGUAGE, LANGUAGES, js_strings


def language(request):
    lang = request.COOKIES.get("lang", DEFAULT_LANGUAGE)
    if lang not in LANGUAGES:
        lang = DEFAULT_LANGUAGE
    return {
        "lang": lang,
        "js_strings": js_strings(lang),
    }


def navigation(request):
    """Expose only the menu data each request needs; do not load the full alert queue."""
    user_roles = []
    open_alert_count = 0
    if request.user.is_authenticated:
        user_roles = list(request.user.groups.values_list("name", flat=True))
        if request.user.is_superuser or {"Platform admin", "Duty operator"}.intersection(user_roles):
            open_alert_count = Alert.objects.filter(status=Alert.Status.PENDING).count()
    return {
        "open_alert_count": open_alert_count,
        "user_roles": user_roles,
    }


def assets(request):
    return {"tailwind_cdn": settings.TAILWIND_CDN}
