// App tests against a fake website: http's MockClient answers like the real API
// (Web/dashboards/mobile/api.py), so no server is needed to run them.
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:firefighter_safety_net/api.dart';
import 'package:firefighter_safety_net/app_state.dart';
import 'package:firefighter_safety_net/data.dart';
import 'package:firefighter_safety_net/main.dart';
import 'package:firefighter_safety_net/token_store.dart';

const _token = 'test-token';

Map<String, dynamic> _guardState(String alertStatus) => {
      'user': {'username': 'guard', 'name': 'Rafiq Mia', 'role': 'guard', 'role_label': 'Security guard'},
      'sites': [
        {
          'id': 1,
          'name': 'Karim General Store',
          'type': 'Grocery store',
          'address': 'Moulvibazar',
          'guard_post': 'Front shutter',
          'lat': 23.716,
          'lng': 90.402,
          'zones': [
            {'name': 'LPG area', 'ignition': 3, 'fuel': 3, 'people': 1, 'value': 2, 'temp': 72.5, 'critical': true},
          ],
          'hazards': [
            {'material': 'LPG cylinders', 'hazard_class': 'Flammable gas', 'quantity': '3 x 12 kg', 'zone': 'LPG area'},
          ],
        },
      ],
      'alerts': [
        {
          'id': 7,
          'site_id': 1,
          'site': 'Karim General Store',
          'zone': 'LPG area',
          'camera': 'CAM-LPG-01',
          'temp': 72.5,
          'trend': '+7.2 °C / min',
          'confidence': 0.86,
          'severity': 'High',
          'detected': '17:41:30',
          'status': alertStatus,
          'guard_seconds_left': alertStatus == 'guard' ? 45 : 0,
          'note': '',
        },
      ],
    };

/// A fake website. [calls] records "METHOD path body" for every request.
class FakeServer {
  final calls = <String>[];
  String alertStatus = 'guard';

  late final client = MockClient((request) async {
    calls.add('${request.method} ${request.url.path} ${request.body}');
    final signedIn = request.headers['Authorization'] == 'Bearer $_token';
    switch (request.url.path) {
      case '/api/v1/auth/login/':
        final body = jsonDecode(request.body) as Map;
        if (body['password'] != 'right') return _json({'error': 'Wrong username or password.'}, 401);
        return _json({'token': _token, 'user': _guardState(alertStatus)['user']});
      case '/api/v1/state/':
        return signedIn ? _json(_guardState(alertStatus)) : _json({'error': 'Authentication is required.'}, 401);
      case '/api/alerts/7/actions/':
        alertStatus = 'cancelled';
        return _json({'id': 7, 'status': 'cancelled'});
      case '/api/v1/auth/logout/':
        return _json({'signed_out': true});
    }
    return _json({'error': 'Not found'}, 404);
  });

  static http.Response _json(Object body, [int status = 200]) => http.Response(
        jsonEncode(body),
        status,
        headers: {'content-type': 'application/json; charset=utf-8'},
      );
}

void main() {
  late FakeServer server;
  late AppState state;

  setUp(() {
    server = FakeServer();
    state = AppState(api: ApiClient(baseUrl: 'https://example.test', client: server.client), tokens: MemoryTokenStore());
  });

  tearDown(() => state.dispose());

  test('a wrong password shows the server message and stays signed out', () async {
    expect(await state.login('guard', 'wrong'), 'Wrong username or password.');
    expect(state.user, isNull);
  });

  test('signing in loads the guard data from the website', () async {
    expect(await state.login('guard', 'right'), isNull);
    expect(state.user?.role, Role.guard);
    expect(state.sites.single.zones.single.critical, isTrue);
    expect(state.guardAlerts.single.secondsLeft, inInclusiveRange(40, 45));
  });

  test('cancelling sends the reason to the website and reloads', () async {
    await state.login('guard', 'right');
    final error = await state.cancelAlert(state.alerts.single, 'Cooking or normal heat');
    expect(error, isNull);
    expect(server.calls, contains(contains('/api/alerts/7/actions/ {"action":"cancel","note":"Cooking or normal heat"}')));
    expect(state.alerts.single.status, AlertStatus.cancelled);
  });

  test('a saved sign-in is restored at start-up', () async {
    final tokens = MemoryTokenStore();
    await tokens.write(_token);
    final restored = AppState(api: ApiClient(baseUrl: 'https://example.test', client: server.client), tokens: tokens);
    await restored.restoreSession();
    expect(restored.user?.username, 'guard');
    restored.dispose();
  });

  testWidgets('sign-in page shows, then the guard screen after signing in', (tester) async {
    await tester.pumpWidget(FireSafetyApp(state: state));
    expect(find.text('Sign in'), findsWidgets);

    await tester.runAsync(() => state.login('guard', 'right'));
    await tester.pump();
    expect(find.text('Security guard'), findsOneWidget);

    await tester.runAsync(state.logout);
    await tester.pump();
  });
}
