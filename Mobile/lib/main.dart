// Firefighter Safety Net: mobile app for guards, firefighters and site owners.
// The control room and admin screens stay on the website.
import 'package:material_ui/material_ui.dart';

import 'app_state.dart';
import 'data.dart';
import 'screens/guard_screen.dart';
import 'screens/login_screen.dart';
import 'screens/owner_screen.dart';
import 'screens/station_screen.dart';
import 'theme.dart';

void main() {
  runApp(FireSafetyApp(state: AppState()));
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
    final user = context.app.user;
    if (user == null) return const LoginScreen();
    return switch (user.role) {
      Role.guard => const GuardHome(),
      Role.officer || Role.firefighter => const StationHome(),
      Role.owner => const OwnerHome(),
    };
  }
}
