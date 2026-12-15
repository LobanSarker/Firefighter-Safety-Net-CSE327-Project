# How the `dashboards` app is organised

The code is split by **feature** (what the website does), and every feature folder
uses the **same file names**, so you always know where to look.

## Where to find things

| I want to change…                                   | Open |
| --------------------------------------------------- | ---- |
| Which URL runs which function                       | `urls.py` |
| Sign-in, owner sign-up, creating accounts, roles    | `accounts/` |
| Owner pages, the site planner, hazards, guard posts | `sites/` |
| Cameras and heat sensors, maintenance, **hardware** | `devices/` |
| Control room decisions, guard countdowns            | `alerts/` |
| Chat between a site and its fire station            | `chat/` |
| Fire station dispatch board, incident log           | `incidents/` |
| Live camera + sensor screens for each role          | `monitoring/` |
| Platform admin: verification requests, users        | `admin_panel/` |
| Home page, language switch, offline worker          | `public/` |
| The mobile app's sign-in, tokens and state reply    | `mobile/` |
| Shared helpers used by every feature                | `core/` |
| Database tables                                     | `models.py` (one file, all tables) |
| HTML / CSS / JavaScript                             | `templates/dashboards/`, `static/dashboards/` |
| Tests                                               | `tests/` (one file per area) |

## What each file in a feature folder does

| File          | Job                                                         | May it change the database? |
| ------------- | ----------------------------------------------------------- | --------------------------- |
| `views.py`    | HTML pages and form posts: check access, call one action or query, render or redirect | No (asks `actions.py`) |
| `api.py`      | Same as views, but replies with JSON for the browser scripts | No (asks `actions.py`) |
| `actions.py`  | Every change: one database transaction + one audit log entry | **Yes — the only place** |
| `queries.py`  | Reads data and shapes it for templates                      | No |
| `rules.py`    | Plain business rules (no database, no requests); easy to test | No |
| `forms.py`    | Form fields and validation                                  | No |

A few folders have one extra file with a clear name: `alerts/deadlines.py` (the 60-second
guard countdown job), `alerts/middleware.py` (runs that job during requests),
`devices/readings.py` (where hardware reports arrive), `admin_panel/documents.py` (the
verification documents), and in `mobile/`: `middleware.py` (signs in requests that carry the
app's token) and `throttle.py` (limits password guessing). `mobile/actions.py` saves sign-in
tokens only; these are not business records, so they get no audit-log entry.

## How a request flows

```
Browser
  │  GET /control-room/          POST /api/alerts/7/actions/
  ▼
urls.py  ──► alerts/views.py           alerts/api.py
               │                         │  1. core/access.py   – is this role allowed?
               │                         │  2. read the JSON / form
               ▼                         ▼
          alerts/queries.py         alerts/actions.py  ── uses ──► alerts/rules.py
               │                         │                         (which role may do what)
               │                         ├──► incidents/actions.py (opens an incident on escalate)
               │                         ├──► sites/actions.py     (updates the site's badge)
               │                         └──► core/audit.py        (writes the audit log)
               ▼                         ▼
          models.py  ◄──────────────────┘   (database)
```

Arrows only point **down**: `core/` never imports a feature, and `actions`, `queries`
and `rules` never import `views` or `api`. `tests/test_architecture.py` checks this.

## Rules of the road

1. A new page → a function in `<feature>/views.py` + one line in `urls.py`.
2. Anything that saves data → a function in `<feature>/actions.py`, wrapped in
   `@transaction.atomic`, that calls `core.audit.record(...)`.
3. Role names → always `core.roles.Role.DUTY_OPERATOR` etc., never typed by hand.
4. Who may open what → `core/access.py` (`role_required`, `api_post`,
   `get_managed_site_or_404`, `can_access_incident`, …).
5. A rule with no database access (scores, thresholds, labels) → `<feature>/rules.py`.

## Adding the hardware later (ESP32 + temperature sensor)

Everything the board sends goes through **one function**:
`devices/readings.py → record_reading(device_identifier, temperature_c=..., at=...)`.
It marks the device online, stores the temperature on its zone, and the monitoring
screens show it at once (they already poll `monitoring/api.py`). The steps still to do
are listed at the top of `devices/readings.py`:

1. a small endpoint in `devices/api.py` that the board posts to,
2. a per-device secret token so only real boards can post,
3. a rule in `devices/rules.py` (e.g. "above 60 °C") that creates an `Alert`,
4. optionally a readings history table for charts.

Nothing else in the site needs to change for the hardware to start reporting.
