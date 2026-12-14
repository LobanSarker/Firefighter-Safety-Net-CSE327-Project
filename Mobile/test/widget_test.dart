import 'package:flutter_test/flutter_test.dart';

import 'package:firefighter_safety_net/app_state.dart';
import 'package:firefighter_safety_net/main.dart';

void main() {
  testWidgets('Sign-in page shows, and a guard can sign in', (tester) async {
    final state = AppState();
    await tester.pumpWidget(FireSafetyApp(state: state));
    expect(find.text('Sign in'), findsWidgets);

    state.login('guard', 'demo1234');
    await tester.pump();
    expect(find.text('Security guard'), findsOneWidget);

    state.dispose();
  });
}
