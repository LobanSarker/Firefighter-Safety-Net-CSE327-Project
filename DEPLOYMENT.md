# Deploying Firefighter Safety Net for free

One website serves both clients. The browser dashboards and the Flutter app sign in with
the **same accounts** and read and write the **same database**, so a change made on one
shows on the other within about 5 seconds.

```
 Android app ─┐   token sign-in (HTTPS)
              ├──► Render free web service ──► Supabase free PostgreSQL
 Web browser ─┘   Django + /api/ endpoints
                         ▲
 cron-job.org ───────────┘  every minute: /api/v1/tasks/process-deadlines/
```

## Why these three services

All three are free without a credit card (checked December 2026; free plans change, so
check the pricing pages before your demo date).

| Service | What it does here | Free-plan limits to know |
| --- | --- | --- |
| **Render** (web service) | Runs Django with Gunicorn over HTTPS at `https://<name>.onrender.com` | Sleeps after 15 min with no traffic, and the first request then takes about 1 minute. 750 instance-hours a month, enough for one service running all month. |
| **Supabase** (PostgreSQL) | The database | 500 MB. Pauses after a week with no activity (the every-minute ping prevents this). |
| **cron-job.org** | Calls the deadline URL every minute | None that matter here. |

Why not the others:

- **Render's own free PostgreSQL** is deleted after 30 days.
- **PythonAnywhere free** has no PostgreSQL and no scheduled tasks.
- **Railway, Fly.io and Koyeb** either need a card or charge for always-on use and cron.
- **Google Cloud Run** works well, but needs a billing account (card).
- **An Oracle Cloud free VM** is always on, but you set up everything yourself.

## Steps

### 1. Create the database (Supabase)

1. Sign up at supabase.com and create a project. Pick the **Southeast Asia (Singapore)** region
   and set a strong database password (keep it somewhere safe).
2. Open **Connect**, find the **Session pooler** connection string, and copy it. It looks like:
   `postgresql://postgres.<project-ref>:<password>@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres`
   - Use the **Session pooler** (port 5432), not "Direct connection". The direct address is
     IPv6-only, and Render can only reach IPv4.
   - Not the "Transaction pooler" (port 6543) either: Django needs session mode.
   - Put your real password in place of `[YOUR-PASSWORD]`. If the password contains `@`, `:`
     or `/`, write them as `%40`, `%3A` and `%2F`.

### 2. Put the code on GitHub `main`

Render deploys from the `main` branch (the `branch:` line in `render.yaml`).

### 3. Create the website (Render)

1. Sign up at render.com with GitHub. Then **New → Blueprint** and pick this repository.
   Render reads `render.yaml` and fills in every setting.
2. When it asks for `DATABASE_URL`, paste the Supabase string from step 1. Then click **Apply**.
3. The first build takes a few minutes. It installs packages, creates the tables, and (because
   `LOAD_DEMO_DATA=True`) loads the demo sites, alerts and the demo accounts (four client
   companies, five guards, the operator, the station officer and so on). Their usernames
   and password are in `notebook.txt`.
4. Open `https://<name>.onrender.com` and sign in as `operator` to check the website works.
5. In Render → your service → **Environment**, set `LOAD_DEMO_DATA` to `False`. Otherwise every
   deploy puts the demo records back to their starting state. Set it to `True` again whenever
   you want a fresh demo.

### 4. Add the every-minute ping (cron-job.org)

1. In Render → **Environment**, copy the value of `CRON_SECRET` (Render generated it).
2. At cron-job.org, create a job:
   - **URL:** `https://<name>.onrender.com/api/v1/tasks/process-deadlines/`
   - **Schedule:** every minute
   - **Advanced → Headers:** add `X-Cron-Secret` with the value you copied.
3. Use **Test run**. The reply should be `{"escalated": 0}`.

The ping does two jobs. It escalates a guard countdown that ran out while nobody had the
site or app open, and it keeps Render from going to sleep. Even without the ping, any page
or app request checks the deadlines first (`PROCESS_DEADLINES_ON_REQUEST=True`).

### 5. Build the Android app for the live site

No Android Studio needed: GitHub builds it.

1. On GitHub, open the repository → **Actions** → **Build Android app** → **Run workflow**.
2. Type the website address, e.g. `https://<name>.onrender.com` (no slash at the end).
   Untick "Show the demo-account buttons" for real users. Click **Run workflow**.
3. After about 5–8 minutes, open the finished run and download
   **firefighter-safety-net-apk** under **Artifacts**. Unzip it to get `app-release.apk`.
4. Copy the APK to a phone and open it (allow "install unknown apps" once).

With Flutter and the Android SDK on your own computer, the same build is:

```bash
cd Mobile
flutter build apk --release --dart-define=API_BASE_URL=https://<name>.onrender.com
```

The file to install is then `Mobile/build/app/outputs/flutter-apk/app-release.apk`.
Add `--dart-define=SHOW_DEMO_ACCOUNTS=false` to hide the demo buttons.

- Each GitHub build is signed with a different temporary key, so Android may refuse to
  install a new APK over an older one. Uninstall the old app first.
- Release builds only talk to `https://` addresses, which Render provides.
- The default `build.gradle.kts` signs release builds with the debug key. That's fine for
  installing the APK directly. Publishing on Google Play needs your own signing key.

## Testing on your own computer first

```powershell
# Terminal 1: the website, reachable from phones on the same Wi-Fi
cd Web
python manage.py runserver 0.0.0.0:8000
```

```powershell
# Terminal 2: the app
cd Mobile
flutter run                                                     # emulator: talks to http://10.0.2.2:8000
flutter run --dart-define=API_BASE_URL=http://192.168.0.10:8000 # a real phone: your PC's Wi-Fi address
```

- For a real phone, add your PC's address to `ALLOWED_HOSTS` in `.env` (for example
  `127.0.0.1,localhost,192.168.0.10`).
- Debug builds may use `http://`. Release builds need `https://`.

To check the app code against the running website without a phone:

```powershell
cd Mobile
flutter test test/live_server_test.dart --dart-define=LIVE_API_URL=http://127.0.0.1:8000
```

## Things to know

- **Uploaded owner documents** are saved on Render's disk, which is wiped on every deploy and
  restart. Owners would need to upload them again after a redeploy. Moving them to Supabase
  Storage would fix this later.
- **Updates reach the app** because it checks the website every 5 seconds while it is open.
  There are no push notifications when the app is closed yet (future work: Firebase Cloud
  Messaging).
- **App sign-ins** last 30 days from the last use. A platform admin can end them all for one
  person by deleting that person's rows under **Api tokens** in `/django-admin/`.
- **Only some roles use the app.** Duty operators and platform admins work on the website; the
  app tells them so if they try to sign in.
