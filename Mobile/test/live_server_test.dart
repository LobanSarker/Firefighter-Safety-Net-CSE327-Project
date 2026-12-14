// Optional check against a real running website (skipped unless a URL is given).
// It only reads data: it signs in with each demo account, loads the state, signs out.
//
//   cd Web && python manage.py runserver 127.0.0.1:8000
//   cd Mobile && flutter test test/live_server_test.dart --dart-define=LIVE_API_URL=http://127.0.0.1:8000
import 'package:flutter_test/flutter_test.dart';

import 'package:firefighter_safety_net/api.dart';
import 'package:firefighter_safety_net/app_state.dart';
import 'package:firefighter_safety_net/data.dart';
import 'package:firefighter_safety_net/token_store.dart';

const liveUrl = String.fromEnvironment('LIVE_API_URL');

void main() {
  for (final account in demoAccounts) {
    test('${account.username} can sign in and load data from $liveUrl', () async {
      final state = AppState(api: ApiClient(baseUrl: liveUrl), tokens: MemoryTokenStore());
      expect(await state.login(account.username, demoPassword), isNull);
      expect(state.user?.role, account.role);
      expect(state.connectionError, isNull);
      if (account.role == Role.guard || account.role == Role.owner) {
        expect(state.sites, isNotEmpty);
      } else {
        expect(state.station.name, isNot(Station.unknown.name));
        expect(state.teams, isNotEmpty);
      }
      await state.logout();
      expect(state.user, isNull);
      state.dispose();
    }, skip: liveUrl.isEmpty ? 'Pass --dart-define=LIVE_API_URL=... to run' : false);
  }
}
