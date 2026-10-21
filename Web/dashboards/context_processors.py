"""
Template context shared by every page (registered in settings.TEMPLATES).

language    reads the visitor's language choice (English or Bangla) from the "lang"
            cookie, which the EN / বাংলা switch sets (see views.set_language). Templates
            use `lang` for <html lang="..."> and the {% t %} tag; JavaScript gets its
            translated strings from `js_strings` (printed by partials/i18n_script.html).

navigation  numbers shown in the menu, e.g. how many alerts wait for a verdict.
"""
from . import mock_data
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
    # Swap for a real query (alerts with status "pending") when the backend is ready.
    return {
        "open_alert_count": sum(1 for a in mock_data.alerts() if a["status"] == "pending"),
    }
