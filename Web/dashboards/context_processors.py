"""
Template context shared by every page (registered in settings.TEMPLATES).

language  reads the visitor's language (English or Bangla) from the "lang" cookie, which
          the EN / বাং switch sets (see views.set_language). Templates use `lang` for
          <html lang="..."> and the {% t %} tag; JavaScript gets its translated strings
          from `js_strings` (printed by partials/i18n_script.html).

assets    whether pages load Tailwind from the internet (settings.TAILWIND_CDN) or from
          the pre-built static/dashboards/css/tailwind.css (default; works offline).
"""
from django.conf import settings

from .translations import DEFAULT_LANGUAGE, LANGUAGES, js_strings


def language(request):
    lang = request.COOKIES.get("lang", DEFAULT_LANGUAGE)
    if lang not in LANGUAGES:
        lang = DEFAULT_LANGUAGE
    return {"lang": lang, "js_strings": js_strings(lang)}


def assets(request):
    return {"tailwind_cdn": settings.TAILWIND_CDN}
