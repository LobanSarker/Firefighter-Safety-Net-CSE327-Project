# Firefighter Safety Net web backend

The Django project is in `Web/`. The dashboards read operational records from relational
models (`Site`, `Zone`, `Device`, `Alert`, `Incident`, `ResponseTeam`, `Hazard`, and
`SiteVerification`). The repeatable demo scenario is stored in
`dashboards/fixtures/demo_data.json` and loaded into the configured database by
`seed_demo_data`; request handlers do not keep a second operational scenario in Python.
Small presentation/configuration values, such as the hardware price book and landing-page
copy, are stored in `DemoDataset` rows.

## Pages and access

| URL | Role |
| --- | --- |
| `/` | Public landing page |
| `/login/` | All accounts |
| `/control-room/` | Duty operator |
| `/control-room/guards/` | Duty operator (which guard is posted at which location) |
| `/messages/` | Security guard, owner or station officer (chat between a site and its fire station) |
| `/guard/` | Security guard assigned to the site |
| `/dispatch/`, `/dispatch/log/` | Station officer or firefighter assigned to a station |
| `/owner/`, `/owner/sites/<id>/`, `/owner/sites/new/` | Site owner or manager |
| `/admin-panel/` | Platform admin |
| `/django-admin/` | Django administration |

Unauthenticated dashboard requests go to sign-in. Dashboard views and write endpoints check
role membership; site and station records are scoped to the user's memberships. Database
writes go through each feature's `actions.py`, run in a transaction, and create audit events.

## Code layout

The `dashboards` app is split into feature folders (`accounts/`, `sites/`, `devices/`,
`alerts/`, `incidents/`, `monitoring/`, `admin_panel/`, `public/`, `mobile/`) plus shared
helpers in `core/`. Every feature uses the same file names (`views.py`, `api.py`, `actions.py`,
`queries.py`, `rules.py`, `forms.py`). See [`dashboards/README.md`](dashboards/README.md)
for the "where to find things" map, the request flow, and how the ESP32-CAM camera reports.

## Write API

All write routes use the logged-in session, CSRF protection, POST-only methods, and
role checks. JSON routes return a consistent JSON error with HTTP 400, 401, 403, 404, or
405 as appropriate. Site creation accepts the form payload from the site planner.

- POST /api/sites/ — create a site, zones, devices, and verification request.
- POST /api/sites/<id>/hazards/ — add a categorized material to a site zone.
- POST /api/sites/<id>/reviewed/ — record a hazard-profile review.
- POST /api/alerts/<id>/actions/ — confirm, monitor, mark false alarm, cancel, or escalate an alert.
- POST /api/incidents/<id>/teams/ — replace the teams assigned to an incident.
- POST /api/incidents/<id>/updates/ — post a message on an active incident (`{"message": "..."}`).
- POST /api/incidents/<id>/close/ — close an incident (`{"outcome": "contained", "summary": "..."}`).
- POST /api/verifications/<id>/decision/ — approve or reject a verification request.
- POST /api/users/<id>/role/ — change an account's dashboard role.
- GET or POST /api/chat/sites/<id>/messages/ — read (`?after=<message id>` for newer ones) or
  send (`{"body": "..."}`) chat messages about one site. Guards and owners of the site, and
  station officers of its nearest fire station, only.

Guard posts are changed with plain form posts from the "Guard posts" page:
`/control-room/guards/sites/<id>/post/` and `/control-room/guards/sites/<id>/remove/<user id>/`.

## Mobile app API

The Flutter app in `../Mobile` signs in to this website with the same accounts and works on
the same database, so a change made in the app shows on the website and the other way
round. Code: `dashboards/mobile/`.

- POST /api/v1/auth/login/ — `{"username", "password", "device"}` returns `{"token", "user"}`.
  Guards, owners, station officers and firefighters only; 10 wrong passwords lock that
  username for 15 minutes.
- POST /api/v1/auth/logout/ — deletes the token that sent the request.
- GET /api/v1/state/ — everything the signed-in user's app screen shows (sites and alerts,
  or station, incidents and teams, plus chat conversations for guards, owners and station
  officers). The app polls it every 5 seconds.
- GET or POST /api/v1/tasks/process-deadlines/ — escalates alerts whose guard countdown ran out; needs the header
  `X-Cron-Secret: <CRON_SECRET>` (see "Deadline processing").

After sign-in the app sends `Authorization: Bearer <token>` with every request. Such requests
count as that user, skip the CSRF check (no cookies are involved) and may call every write
route listed above, with the same role checks. Tokens are stored as SHA-256 hashes and
expire after 30 days without use. Browser-session requests still need CSRF as before.

## Frontend design

The pages use the original frontend design (Rayeed): dark sidebar with coloured role dots,
a header bar with the page title, cream page background, simple cards, chips and tables.
The backend views, data, forms and API above are unchanged; the templates read the same
context they always did.

- **Shared look:** `templates/dashboards/base.html`, `partials/sidebar.html`,
  `partials/nav_links.html` and `static/dashboards/css/app.css`. Component classes such as
  `card`, `btn`, `chip`, `stat`, `kpi` and `data-table` are styled there, so a new page
  that uses them matches automatically.
- **Colours** are CSS variables (`:root` for light, `html.dark` for dark). Use the theme
  classes (`bg-card`, `bg-cream`, `text-ink`, `text-muted`, `border-line`, `bg-side`)
  instead of fixed ones like `bg-white`. `bg-page` and `bg-night` still work as aliases.
- **English / Bangla:** wrap new text in `{% t "..." %}` and add its Bangla to
  `dashboards/translations.py` (texts used in JavaScript also go in `JS_STRINGS`).

## Works offline

Pages need no internet, which helps for demos in class:

- **Tailwind** is pre-built into `dashboards/static/dashboards/css/tailwind.css` (only the
  classes the templates and scripts use).
- **Leaflet** (map code) is stored in `dashboards/static/dashboards/vendor/leaflet/`.
- Only the **street map** behind the dispatch markers and the GPS-pin map needs internet;
  without it the dispatch board says so and the markers still show the locations.

**After adding new Tailwind classes**, rebuild the CSS (needs Node.js), from `Web/`:

```bat
npx tailwindcss@3.4.16 -c tailwind/tailwind.config.js -i tailwind/input.css -o dashboards/static/dashboards/css/tailwind.css --minify
```

No Node.js? Put `TAILWIND_CDN=True` in `.env` to load Tailwind from the internet instead.
Rebuild the CSS before committing so offline still works.

## Local setup (PowerShell on Windows)

The project uses **PostgreSQL** everywhere (your computer, CI and production). Install
PostgreSQL 17 first (`winget install PostgreSQL.PostgreSQL.17`, or the installer from
postgresql.org), then create the project's database user and database once:

```powershell
& "C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -c "CREATE ROLE firefighter LOGIN PASSWORD 'choose-a-password' CREATEDB;"
& "C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -c "CREATE DATABASE firefighter OWNER firefighter;"
```

`CREATEDB` lets `manage.py test` create its own temporary test database. Put the same
password in `DATABASE_URL` in `.env` (see [Database configuration](#database-configuration)).

Then run these from the repository root:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r .\requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
Set-Location .\Web
python manage.py migrate
python manage.py seed_demo_data
python manage.py setup_demo_accounts
python manage.py runserver
```

## Demo accounts

`setup_demo_accounts` creates logins for every role so the whole service can be shown from
start to finish. The password for all of them is `demo1234`. The demo has three sides:
**Firefighter Safety Net** (our company, which provides the service), **four client
companies** with seven locations around Dhaka, and **Lalbagh Fire Station** (which responds).

| Username | Role | Organisation | Opens |
| --- | --- | --- | --- |
| `admin` | Platform admin | Firefighter Safety Net | Verifications and users |
| `operator` | Duty operator | Firefighter Safety Net · Safety Control Room | Live alert queue, Guard posts |
| `officer` | Station officer | Lalbagh Fire Station | Dispatch board, Messages |
| `firefighter` | Firefighter | Lalbagh Fire Station | Dispatch board |
| `owner` | Owner / manager | Karim Traders Ltd. — Karim Traders Godown, Karim General Store | My sites |
| `owner2` | Owner / manager | Sunrise School Trust — Sunrise School | My sites |
| `owner3` | Owner / manager | Rahman Garments Ltd. — Rahman Garments Factory, Rahman Garments Warehouse | My sites |
| `owner4` | Owner / manager | City Care Hospital — City Care Hospital, City Care Diagnostic Centre | My sites |
| `guard` | Security guard | Posted at Karim Traders Godown, Karim General Store | Guard alerts |
| `guard2` | Security guard | Posted at Sunrise School | Guard alerts |
| `guard3` | Security guard | Posted at Rahman Garments Factory | Guard alerts |
| `guard4` | Security guard | Posted at Rahman Garments Warehouse | Guard alerts |
| `guard5` | Security guard | Posted at City Care Hospital, City Care Diagnostic Centre | Guard alerts |

A suggested demo path: `owner` shows a site and its hazard profile → `operator` confirms
an alert in the live queue → `guard` sees the 60-second countdown → `officer` assigns a
team on the dispatch board → `firefighter` reads the briefing and posts an update →
`admin` approves a new site. Also: `operator` moves a guard to another location on
"Guard posts", and `guard` and `officer` write to each other on "Messages".

Running the command again repairs the accounts' roles and site/station links without
changing existing passwords (guard posts go back to the table above); add
`--reset-passwords` to set every demo password back to `demo1234`.
With `DEBUG=False` (a hosted demo) it also needs `--force`. Never use these accounts on a
real deployment.

Open http://127.0.0.1:8000/ and sign in with one of the demo accounts above. For your own
administrator account, run `python manage.py createsuperuser`. A superuser can inspect
every dashboard and administer memberships. For role-specific accounts, create regular
users at `/django-admin/`, assign one of the groups created by `seed_demo_data`, and set
site/station memberships:

- `Site.owner` or an owner `SiteMembership` gives an owner access to that site.
- A guard needs a guard `SiteMembership` for each assigned site.
- A station officer or firefighter needs a `StationMembership` for the station they serve.
- Only a Django superuser can grant `Platform admin` access.

If you add or change models, create and review a migration before applying it:

```powershell
python manage.py makemigrations dashboards
python manage.py migrate
```

To restore the existing fictional scenario from its fixture, run
`python manage.py seed_demo_data` again while `DEBUG=True`. The command refreshes
fixture-backed rows by stable demo keys, leaves the scenario visible through the database,
and does not create accounts or passwords. With `DEBUG=False`, it refuses to write demo
records unless you explicitly pass `--force`.

## Database configuration

PostgreSQL is the only supported database. The connection comes from `DATABASE_URL` in the
repository-root `.env`; the site refuses to start without it.

```dotenv
DATABASE_URL=postgresql://firefighter:password@localhost:5432/firefighter
# disable for PostgreSQL on your own computer, require for a hosted database
DB_SSLMODE=disable
```

The PostgreSQL driver (`psycopg`) is included in `requirements.txt`. Back up the database before
applying production migrations or reseeding demonstration data.

## Deadline processing

New alerts have no timer: they wait for the duty operator to decide. The app's only
automatic transition is the guard countdown. After the operator confirms an alert, the
site's guard has 60 seconds to cancel it; if the guard does not, the alert escalates to the
fire station. This check runs in the `process_alert_deadlines` management command. Run it repeatedly
in a separate local PowerShell window for an interactive demonstration:

```powershell
while ($true) { python manage.py process_alert_deadlines; Start-Sleep -Seconds 2 }
```

Stop it with Ctrl+C. Two more ways run the same check, so a deployment on a free plan with no
background worker still escalates on time (running several at once is safe):

- **During requests.** With `PROCESS_DEADLINES_ON_REQUEST=True` (the default), any page or API
  request checks the deadlines first, at most once every 5 seconds. While the guard's app is
  open it polls every 5 seconds, so an expired countdown escalates within about 5 seconds.
- **Every-minute ping.** Set `CRON_SECRET` and have a free scheduler (cron-job.org) call
  `/api/v1/tasks/process-deadlines/` every minute with the header `X-Cron-Secret`. This also
  keeps a free Render service awake. See `../DEPLOYMENT.md`.

## Production settings

Set `DEBUG=False`, a newly generated `SECRET_KEY`, the real `ALLOWED_HOSTS`, and—when needed—
`CSRF_TRUSTED_ORIGINS` in the environment. Configure HTTPS at the edge and keep secure
cookies, HSTS, and SSL redirect enabled. Set `TRUST_PROXY_SSL_HEADER=True` only when a
trusted reverse proxy overwrites `X-Forwarded-Proto`. Collect static assets with
`python manage.py collectstatic` and run `python manage.py check --deploy` against the actual
deployment environment. HSTS subdomain and preload flags should be enabled only after
confirming the entire domain is HTTPS-only. Do not use Django's development server for
production traffic.

## Creating accounts (no email)

The site never sends email. Every account is created with a username and password that is
typed in by the person creating it, and the account can sign in immediately:

- **Platform admin** creates an account of any role from **Platform admin → Users and roles →
  Create an account**, choosing the role, username, password, and (when the role needs it)
  the fire station or guarded site. Only a superuser can create another platform admin.
  The admin then shares the login details with the person.
- **Station officers** add firefighters to their own station from the dispatch board.
- **Owners and managers** add security guards to one of their sites from the site detail page.
- **Owners and managers** can also register themselves at `/signup/owner/`, choosing their own
  username and password. They can add business contact details and optionally upload a PDF,
  JPG, or PNG supporting document (up to 5 MB). The document is stored under
  `private_uploads/` and can be downloaded only by a platform administrator.

Passwords must pass Django's password validators (minimum length, not too common, not all
digits, not too similar to the username). Station officers and firefighters must be assigned
a station, and security guards a site, so their dashboards are scoped from the first sign-in.
The admin can change an existing user's role from the same list; the user is not notified.

Owners can configure a camera URL and view MJPEG image streams or browser-compatible
MP4/WebM video on their site detail page. The page also shows each camera's last heartbeat
stored in the database. A camera shows as stale after 15 minutes without a heartbeat. Owners can add inspection, cleaning, repair, and replacement
records from the same page. An ESP32-CAM can upload its own pictures to the website
(`Hardware/esp32cam/`, `dashboards/devices/frames.py`): a camera listed in the
`CAMERA_TOKENS` setting is shown from its uploads, refreshed every second, on every
monitoring page. In the demo data that is `CAM-2-1` at Karim Traders Godown.
The website also checks those pictures for fire and smoke with the project's trained
ResNet18 model (`AI/weights/fire_resnet18.onnx`, run with OpenCV by
`dashboards/devices/fire_ai.py`; set `FIRE_AI_KIND=yolo` to use the YOLOv8 model
`AI/weights/best.onnx` instead): about every 1.5 seconds. Clear fire (each model has its
own level, in `THRESHOLDS` in `fire_ai.py`) opens an alert for the duty operator at once;
weaker fire and smoke need 3 of the last 5 checks (`alerts/actions.raise_camera_alert`).
The camera tile shows the AI's latest result as a badge (no box is drawn over the picture). The camera AI is the only fire
detector; there are no temperature sensors. There is no RTSP-to-browser gateway, so other
live streams need one to be configured separately.

## Incident updates, offline briefings, and closeout

Station officers and firefighters can post timestamped updates on active dispatch cards and
acknowledge one another's updates. The messages, acknowledgements, team assignments, and
closeout events are included in the station incident timeline.

When the dispatch board is opened online, a short-lived briefing for active incidents is kept
in that browser tab's `sessionStorage`. It includes the site address, hazards, exits, assigned
teams, and recent updates. The service worker caches only a static offline shell; it never
caches authenticated HTML or live API responses. The offline copy expires after eight hours
and is cleared when the user signs out. It can be opened from **Dispatch board → Open saved
offline briefing**. Treat it as potentially out of date; it is for reference during an outage.

Station officers can close an active incident from its dispatch card by recording an outcome,
a closeout summary, and optional after-action notes. Closing releases assigned teams, marks the
linked alert closed, and makes the report searchable from **Incident log and analytics**.
Response and team-assignment times are calculated from the saved incident and audit timestamps.

## Verification

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test dashboards
```

The tests live in `dashboards/tests/`, one file per area. They cover the alert and deadline
state transitions, incident/hazard creation, station assignment boundaries, site verification,
login/role enforcement, API methods, site submission persistence, end-to-end flows for each
role, camera heartbeats and picture uploads (`devices/readings.py`, `devices/frames.py`),
the fire AI (`devices/fire_ai.py`), and the folder structure itself
(`test_architecture.py`).

### Continuous integration

GitHub Actions runs the same three commands on every push and pull request
(`.github/workflows/ci.yml`) against a temporary PostgreSQL 17 server. A separate job loads the
site with production settings (`DEBUG=False`) and runs `check --deploy` and `collectstatic`.
Results appear as a check mark or red X next to each commit, with details on the repository's
**Actions** tab.

## Integration boundary

This backend now persists the demo's sites, zones, devices, alerts, incidents, assignments,
verifications, and audit history. It connects to one kind of physical device, an ESP32-CAM
camera that uploads pictures (`Hardware/esp32cam/`); the website's fire AI checks those
pictures. It does not deliver SMS/push notifications or send dispatch messages to an
external fire-service system. Camera URLs can be configured for browser playback, but a
separate camera streaming gateway is needed for RTSP devices. Those providers need credentials,
protocols, and device contracts before the dashboard's recorded state can represent live
RTSP video or external dispatch delivery.
