// Firefighter Safety Net: mobile app for guards, firefighters and site owners.
// It signs in to the same website (same accounts, same data); the control room and
// admin screens stay on the website. See api.dart for how to point it at a server.
import 'package:material_ui/material_ui.dart';

import 'app_state.dart';
import 'data.dart';
import 'screens/guard_screen.dart';
import 'screens/login_screen.dart';
import 'screens/owner_screen.dart';
import 'screens/station_screen.dart';
import 'theme.dart';
import 'widgets.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized(); // needed before reading secure storage
  final state = AppState();
  state.restoreSession(); // carries on signed in if a token was saved last time
  runApp(FireSafetyApp(state: state));
}

class FireSafetyApp extends StatelessWidget {
  const FireSafetyApp({super.key, required this.state});
  final AppState state;

  @override
  Widget build(BuildContext context) {
    return AppScope(
      state: state,
      child: ListenableBuilder(
        listenable: state,
        builder: (context, _) => MaterialApp(
          title: 'Firefighter Safety Net',
          debugShowCheckedModeBanner: false,
          theme: buildTheme(Brightness.light),
          darkTheme: buildTheme(Brightness.dark),
          themeMode: state.themeMode,
          home: const RootSwitch(),
        ),
      ),
    );
  }
}

/// Shows the sign-in page, or the home screen for the signed-in role.
class RootSwitch extends StatelessWidget {
  const RootSwitch({super.key});

  @override
  Widget build(BuildContext context) {
    final app = context.app;
    if (app.restoring) {
      return const Scaffold(body: Center(child: LogoMark(size: 56)));
    }
    final user = app.user;
    if (user == null) return const LoginScreen();
    final home = switch (user.role) {
      Role.guard => const GuardHome(),
      Role.officer || Role.firefighter => const StationHome(),
      Role.owner => const OwnerHome(),
    };
    return Column(
      children: [
        Expanded(child: home),
        if (app.connectionError != null) const OfflineBanner(),
      ],
    );
  }
}

/// A thin bar at the bottom while the website cannot be reached.
class OfflineBanner extends StatelessWidget {
  const OfflineBanner({super.key});

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return Material(
      color: p.amber,
      child: SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
          child: Row(
            children: [
              const Icon(Icons.cloud_off, size: 18, color: Colors.black87),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  context.t('Offline: showing the last data. Retrying…'),
                  style: const TextStyle(color: Colors.black87, fontWeight: FontWeight.w600),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
