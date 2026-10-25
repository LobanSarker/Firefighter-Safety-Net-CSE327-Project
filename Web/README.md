# Web — Firefighter Safety Net dashboards

Django project for all web dashboards. The frontend lives in the `dashboards` app and
loads demonstration records from SQLite through the `DemoDataset` model. The repeatable
seed source is `dashboards/fixtures/demo_data.json`; views do not keep a second copy of
the scenario in Python.

## Pages

| URL | Who uses it |
| --- | --- |
| `/` | Public landing page — the problem, how it works, plans, team |
| `/login/` | Everyone (preview links to each role for now) |
| `/control-room/` | Safety Control Room duty operator — alert queue, 30 s verdict, guard countdown, escalate |
| `/dispatch/` | Fire station officer — map, incidents by severity and distance, assign / reassign teams, hazard briefing preview |
| `/dispatch/log/` | Fire station officer — incident timelines and basic analytics |
| `/owner/` and `/owner/sites/<id>/` | Owner / manager — verified alerts, Emergency escalate, zone scoring, hazard profile, hardware estimate |
| `/owner/sites/new/` | Owner / manager — register a site, rate zones, live camera/sensor plan and cost |
| `/admin-panel/` | Platform admin — analytics, verifications, users and roles, hazard catalogue, AI model versions |
| `/django-admin/` | Django's built-in admin (backend) |

Buttons that change data (Confirm, Assign, Approve, Add material, ...) only show what would
happen for now. That code is in `static/dashboards/js/app.js` (shared), `js/dispatch.js`
and `js/add_site.js`, and each handler is where the backend's POST request will go.

## Look and feel (Tailwind CSS)

Pages are styled with Tailwind classes (loaded from the Tailwind CDN in
`templates/dashboards/partials/theme_head.html`). A few reusable pieces used on many pages
(`card`, `btn`, `chip`, `kpi`, `data-table`, the switches) are defined in
`static/dashboards/css/app.css`.

Icons: `{% icon "bell" %}` draws a line icon (list of names in `templatetags/ui_tags.py`).

## Light and dark mode

The sun/moon switch in the top bar changes the theme. The first visit follows the computer's
setting; after a click, the choice is remembered in that browser. Colours live as CSS
variables in `app.css` (`:root` for light, `html.dark` for dark), so use the theme classes
instead of fixed ones like `bg-white`:

| Class | Use |
| --- | --- |
| `bg-page` | page background |
| `bg-card`, `border-line` | panels and their borders |
| `bg-soft` | light grey fills |
| `text-ink`, `text-muted` | main and secondary text |
| `bg-night` | surfaces that stay dark in both themes |
| `fire`, `teal`, `navy`, `amber` | accent and status colours, e.g. `text-fire` |

## English / Bangla

The **EN | বাং** switch in the top bar changes the language. It opens `/language/bn/` (or
`/en/`), which saves the choice in a `lang` cookie and returns to the same page.

- In templates, wrap text in `{% t "Live alert queue" %}`. It also works with variables
  (`{% t a.status_label %}`) and placeholders (`{% t "{n} min ago" n=inc.minutes_since %}`).
- `{% num value %}` shows numbers with Bangla digits in Bangla mode (26,659 -> ২৬,৬৫৯).
- In JavaScript, use `t("...")` and `num(...)` from `app.js`.
- All Bangla text is in **`dashboards/translations.py`** as `"English": "বাংলা"` pairs.
  To add a text: wrap it in `{% t %}` (or `t()`), then add its Bangla there. Texts used by
  JavaScript must also be listed in `JS_STRINGS` in the same file.
- A text with no Bangla entry is shown in English, so a missing one never breaks a page.
- Names of people, sites and zones are user data and are shown as typed.

## Run it locally (Windows)

From the repo root (`F:\327_Project`):

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
cd Web
python manage.py migrate
python manage.py seed_demo_data
python manage.py runserver
```

Then open http://127.0.0.1:8000/. Needs Python 3.12 or newer and an internet connection
(Tailwind, Leaflet and map tiles load from CDNs).

The seed command is safe to rerun: it refreshes the 24 database-backed demo datasets
without creating duplicate keys. Operational dashboard records are fictional
demonstration placeholders. To view and edit them at `/django-admin/` under
**Demo datasets**, first create a staff account with `python manage.py createsuperuser`.

## For the backend (Fuad)

- Put backend apps (models, REST API, Celery, escalation) in this same Django project,
  e.g. `python manage.py startapp alerts`, and add them to `INSTALLED_APPS`.
- `dashboards/mock_data.py` contains database queries and presentation helpers only.
- Each view calls a `mock_data.*()` accessor, which reads its dataset from SQLite. Replace
  the demo storage with domain models or an API while keeping the same field names and the
  templates will continue to work.
- Field shapes are represented in `dashboards/fixtures/demo_data.json`.

## Files

```
Web/
  manage.py
  firefighter/            project settings and root urls
  dashboards/
    models.py             SQLite model for demonstration datasets
    fixtures/demo_data.json repeatable seed source; runtime reads SQLite
    management/commands/seed_demo_data.py refreshes demo records
    mock_data.py          database accessors and presentation helpers
    translations.py       English -> Bangla text for the whole site
    context_processors.py language + menu numbers for every page
    templatetags/         {% t %}, {% num %} (language) and {% icon %} tags
    views.py, urls.py
    templates/dashboards/ one template per page + base.html + partials/
    static/dashboards/    css/app.css, js/app.js, js/dispatch.js, js/add_site.js
```
