# Web — Firefighter Safety Net dashboards

Django project for all web dashboards. The frontend lives in the `dashboards` app and
currently runs on **sample data** (`dashboards/mock_data.py`) until the backend is ready.

## Pages

| URL | Who uses it |
| --- | --- |
| `/login/` | Everyone (preview links to each role for now) |
| `/control-room/` | Safety Control Room duty operator — alert queue, 30 s verdict |
| `/dispatch/` | Fire station officer — map, incidents, assign teams |
| `/owner/` and `/owner/sites/<id>/` | Owner / manager — sites, zone scoring, hazard profile |
| `/admin-panel/` | Platform admin — verifications and users |
| `/django-admin/` | Django's built-in admin (backend) |

## Light and dark mode

Every page has a sun/moon button in the top right. The first visit follows the computer's
setting; after a click, the choice is remembered in that browser. Colours live as CSS
variables in `static/dashboards/css/app.css` (`:root` for light, `html.dark` for dark), so
use the theme classes (`bg-card`, `bg-cream`, `text-ink`, `text-muted`, `border-line`,
`bg-side`) instead of fixed ones like `bg-white`.

## English / Bangla

The **EN | বাং** switch next to the light/dark button changes the language. It opens
`/language/bn/` (or `/en/`), which saves the choice in a `lang` cookie and returns to the
same page.

- In templates, wrap text in `{% t "Live alert queue" %}`. It also works with variables
  (`{% t a.status_label %}`) and placeholders (`{% t "{n} min ago" n=inc.minutes_since %}`).
- `{% num value %}` shows numbers with Bangla digits in Bangla mode (26,659 -> ২৬,৬৫৯).
- In JavaScript, use `t("...")` and `num(...)` from `app.js`.
- All Bangla text is in **`dashboards/translations.py`** as `"English": "বাংলা"` pairs.
  Texts used by JavaScript must also be listed in `JS_STRINGS` there.
- A text with no Bangla entry is shown in English, so a missing one never breaks a page.
- Names of people, sites, zones and materials are user data and are shown as typed.

## Works offline

Pages need no internet, which helps for demos in class:

- **Tailwind** is pre-built into `dashboards/static/dashboards/css/tailwind.css` (only the
  classes our templates use).
- **Leaflet** (the map code) is stored in `dashboards/static/dashboards/vendor/leaflet/`.
- Only the **street map** behind the dispatch markers needs internet; without it the page
  says so and the markers still show the locations.

**After adding new Tailwind classes** to a template, rebuild the CSS (needs Node.js), from
the `Web` folder:

```bat
npx tailwindcss@3.4.16 -c tailwind/tailwind.config.js -i tailwind/input.css -o dashboards/static/dashboards/css/tailwind.css --minify
```

No Node.js? Put `TAILWIND_CDN=True` in `.env` and the pages load Tailwind from the internet
instead, which picks up any class. Rebuild the CSS before committing so offline still works.

## Run it locally (Windows)

From the repo root (`F:\327_Project`):

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
cd Web
python manage.py runserver
```

Then open http://127.0.0.1:8000/. Needs Python 3.12 or newer. Internet is only needed for
the street map on the dispatch board.

## For the backend (Fuad)

- Put backend apps (models, REST API, Celery, escalation) in this same Django project,
  e.g. `python manage.py startapp alerts`, and add them to `INSTALLED_APPS`.
- `dashboards/models.py` is intentionally empty — models belong to the backend apps.
- Each view in `dashboards/views.py` calls a `mock_data.*()` function. Replace that call
  with a real query that returns the **same field names** and the templates keep working.
- Field names the templates expect are documented by the dicts in `mock_data.py`.

## Files

```
Web/
  manage.py
  firefighter/            project settings and root urls
  dashboards/
    mock_data.py          sample data (swap for real queries)
    views.py, urls.py
    templates/dashboards/ one template per page + base.html + partials/
    static/dashboards/    app.css, app.js
```
