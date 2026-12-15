# Firefighter Safety Net: mobile app

Flutter app for **security guards, site owners, station officers and firefighters**. It signs
in to the Django website in `../Web` with the same accounts and works on the same data:

- **Guard:** cancel a false alarm (with a reason) or report a real fire within the 60-second
  countdown.
- **Owner:** see each site's zones, heat readings and hazards; press "Emergency escalate".
- **Station officer / firefighter:** see active incidents, assign teams, post updates,
  close incidents (officer only).
- **Messages tab (guard, owner, station officer):** chat about a site with its nearest fire
  station. The same conversations appear on the website's "Messages" page.

The control room (duty operator) and the platform admin stay on the website.

## How it talks to the website

| File | Job |
| --- | --- |
| `lib/api.dart` | Every HTTP call to the website, and the server address (`API_BASE_URL`) |
| `lib/token_store.dart` | Keeps the sign-in token in the phone's secure storage |
| `lib/app_state.dart` | Signed-in user and data. Reloads every 5 s; each button sends its change, then reloads |
| `lib/data.dart` | Models, each with `fromJson()` for the website's JSON |
| `lib/screens/` | One file per screen |

The website side is in `Web/dashboards/mobile/`. Its endpoints are listed in `Web/README.md`
under "Mobile app API".

## Run it

The website must be running first (see `../Web/README.md`).

```bash
flutter pub get
flutter run                                                       # Android emulator -> http://10.0.2.2:8000
flutter run --dart-define=API_BASE_URL=http://192.168.0.10:8000   # real phone on the same Wi-Fi
```

Build for the hosted website (see `../DEPLOYMENT.md`). Without Android tools on your
computer, use GitHub → Actions → **Build Android app** instead; it gives you the APK to download.

```bash
flutter build apk --release --dart-define=API_BASE_URL=https://<name>.onrender.com
```

| Build option | Effect |
| --- | --- |
| `--dart-define=API_BASE_URL=...` | The website's address |
| `--dart-define=SHOW_DEMO_ACCOUNTS=false` | Hide the demo-account buttons on the sign-in page |

## Tests

```bash
flutter analyze
flutter test                     # uses a fake server, no website needed
flutter test test/live_server_test.dart --dart-define=LIVE_API_URL=http://127.0.0.1:8000
```

The last command signs in with each demo account on a running website. It only reads data.
