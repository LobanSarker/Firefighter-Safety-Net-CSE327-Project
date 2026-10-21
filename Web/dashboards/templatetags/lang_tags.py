"""
Template tags for the English / Bangla switch. They are loaded on every template
automatically (see "builtins" in settings.py), so no {% load %} is needed.

    {% t "Live alert queue" %}             -> "লাইভ সতর্কতা তালিকা" in Bangla mode
    {% t a.status_label %}                 -> works with variables too
    {% t "Site {n}" n=forloop.counter %}   -> fills in {n}; digits become Bangla digits
    {% num site.camera_count %}            -> "5" in English, "৫" in Bangla

Text with no Bangla entry in translations.py is shown in English, so nothing breaks.
"""
from django import template

from ..translations import local_digits, translate

register = template.Library()


@register.simple_tag(takes_context=True)
def t(context, text, **values):
    """Translate `text` into the page's language and fill in any {placeholders}."""
    if text is None:
        return ""
    lang = context.get("lang", "en")
    result = translate(str(text), lang)
    if values:
        result = result.format(**{key: local_digits(value, lang) for key, value in values.items()})
    return result


@register.simple_tag(takes_context=True)
def num(context, value):
    """Show a number with Bangla digits in Bangla mode (e.g. 26,659 -> ২৬,৬৫৯)."""
    return local_digits(value, context.get("lang", "en"))
