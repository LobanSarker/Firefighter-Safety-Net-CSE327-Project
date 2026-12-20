# How the `dashboards` app is organised

The code is split by **feature** (what the website does), and every feature folder
uses the **same file names**, so you always know where to look.

## Where to find things

| I want to change…                                   | Open |
| --------------------------------------------------- | ---- |
| Which URL runs which function                       | `urls.py` |
| Sign-in, owner sign-up, creating accounts, roles    | `accounts/` |
| Owner pages, the site planner, hazards, guard posts | `sites/` |
| Cameras, fire AI, maintenance, **hardware**         | `devices/` |
| Control room decisions, guard countdowns            | `alerts/` |
| Chat between a site and its fire station            | `chat/` |
| Fire station dispatch board, incident log           | `incidents/` |
| Live camera screens for each role                   | `monitoring/` |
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
`devices/readings.py` (the camera heartbeat), `devices/frames.py` (camera picture uploads),
`devices/fire_ai.py` (the fire and smoke AI), `admin_panel/documents.py` (the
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

## How the ESP32-CAM camera reports

The camera is the only device that detects fire. Each zone of a new site gets one
(`devices/actions.add_zone_devices`). The ESP32-CAM board (`Hardware/esp32cam/`) reports
like this:

1. It posts a JPEG about once a second to `/api/devices/<identifier>/frame/`
   (`devices/api.upload_frame`), with its secret key in the `X-Device-Token` header.
   Keys are listed in the `CAMERA_TOKENS` setting.
2. `devices/frames.py` keeps only the newest picture, in a disk cache, not the database.
3. At most every 30 seconds an upload also records a heartbeat through **one function**:
   `devices/readings.py → record_reading(device_identifier, at=...)`. It marks the camera
   online, updates its "last seen" time, and marks its zone reachable again.
4. The fire AI (`devices/fire_ai.py`) checks the pictures for fire and smoke and opens an
   alert for the duty operator (`alerts/actions.raise_camera_alert`).
5. The monitoring screens poll `.../sites/<id>/device-status/` (`monitoring/api.py`,
   `devices/queries.live_readings`), which returns `{"devices": [...]}` with each camera's
   online / stale / offline status and last-seen time.
