// Talks to the website's API. Every request after sign-in carries the token:
//   Authorization: Bearer <token>
// The endpoints are listed in Web/dashboards/mobile/api.py and Web/dashboards/urls.py.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:http/http.dart' as http;

/// The website's address. Pick it when building the app:
///   flutter run --dart-define=API_BASE_URL=http://192.168.0.10:8000
///   flutter build apk --dart-define=API_BASE_URL=https://your-site.onrender.com
/// Without it: the Android emulator's address for "this computer" (10.0.2.2),
/// or 127.0.0.1 when the app runs in a browser.
const String _configuredBaseUrl = String.fromEnvironment('API_BASE_URL');

String defaultBaseUrl() {
  if (_configuredBaseUrl.isNotEmpty) return _configuredBaseUrl;
  return kIsWeb ? 'http://127.0.0.1:8000' : 'http://10.0.2.2:8000';
}

/// An error worth showing to the user. [status] is the HTTP status (0 = no connection).
class ApiException implements Exception {
  const ApiException(this.message, {this.status = 0});
  final String message;
  final int status;

  /// The server no longer accepts the token: sign in again.
  bool get signedOut => status == 401;

  @override
  String toString() => message;
}

class ApiClient {
  ApiClient({String? baseUrl, http.Client? client})
      : baseUrl = (baseUrl ?? defaultBaseUrl()).replaceAll(RegExp(r'/+$'), ''),
        _http = client ?? http.Client();

  final String baseUrl;
  final http.Client _http;

  /// Set after sign-in (and when a saved sign-in is restored).
  String? token;

  /// How long to wait for one reply. On Render's free plan the website sleeps after
  /// 15 minutes without visitors and needs up to a minute to wake up, so the first
  /// request after a quiet spell is slow. Once awake, replies take well under a second.
  static const _timeout = Duration(seconds: 90);

  // ---------- Sign in ----------

  /// Returns the token and the user's details ({"username", "name", "role", "role_label"}).
  Future<(String, Map<String, dynamic>)> login(String username, String password, {String device = ''}) async {
    final body = await _send('POST', '/api/v1/auth/login/',
        body: {'username': username, 'password': password, 'device': device}, auth: false);
    final newToken = body['token'];
    if (newToken is! String || newToken.isEmpty) {
      throw const ApiException('The server sent an unexpected reply. Please try again.');
    }
    token = newToken;
    return (newToken, (body['user'] as Map).cast<String, dynamic>());
  }

  Future<void> logout() => _send('POST', '/api/v1/auth/logout/');

  // ---------- Reading ----------

  /// Everything the signed-in user's screen shows (see Web/dashboards/mobile/queries.py).
  Future<Map<String, dynamic>> state() => _send('GET', '/api/v1/state/');

  // ---------- Buttons (the same endpoints the website's own buttons use) ----------

  /// action: "cancel" (with an optional note), "guard_confirm" or "owner_escalate".
  Future<void> alertAction(int alertId, String action, {String? note}) =>
      _send('POST', '/api/alerts/$alertId/actions/', body: {'action': action, 'note': ?note});

  Future<void> assignTeams(int incidentId, List<int> teamIds) =>
      _send('POST', '/api/incidents/$incidentId/teams/', body: {'team_ids': teamIds});

  Future<void> postUpdate(int incidentId, String message) =>
      _send('POST', '/api/incidents/$incidentId/updates/', body: {'message': message});

  /// outcome: "contained", "resolved", "no_fire" or "transferred".
  Future<void> closeIncident(int incidentId, String outcome) =>
      _send('POST', '/api/incidents/$incidentId/close/', body: {'outcome': outcome});

  /// The firefighter's "I have read it" for one incident update (a read receipt).
  Future<void> acknowledgeUpdate(int updateId) =>
      _send('POST', '/api/incident-updates/$updateId/acknowledge/');

  // ---------- Owner: hazard list ----------

  Future<void> addHazard(int siteId, {required String material, required String hazardClass,
          required String quantity, required String zone}) =>
      _send('POST', '/api/sites/$siteId/hazards/', body: {
        'material': material,
        'hazard_class': hazardClass,
        'quantity': quantity,
        'zone': zone,
      });

  /// "The hazard list is still correct" (resets the 90-day reminder).
  Future<void> markReviewed(int siteId) => _send('POST', '/api/sites/$siteId/reviewed/');

  /// Full address and sign-in header for a protected file such as a floor plan.
  String fileUrl(String path) => path.startsWith('http') ? path : '$baseUrl$path';
  Map<String, String> get authHeaders => {if (token != null) 'Authorization': 'Bearer $token'};

  /// A camera's latest AI check ({"state": "fire" | "smoke" | "clear" | "waiting" | "off", ...}),
  /// or null when it cannot be read right now. The signed link is the permission.
  Future<Map<String, dynamic>?> cameraAiStatus(String path) async {
    try {
      final response = await _http.get(Uri.parse(fileUrl(path))).timeout(const Duration(seconds: 8));
      if (response.statusCode != 200) return null;
      final value = jsonDecode(utf8.decode(response.bodyBytes));
      return value is Map ? value.cast<String, dynamic>() : null;
    } catch (_) {
      return null;
    }
  }

  // ---------- Chat with the fire station ----------

  /// Send a chat message about one site (the conversations come with state()).
  Future<void> sendChatMessage(int siteId, String body) =>
      _send('POST', '/api/chat/sites/$siteId/messages/', body: {'body': body});

  // ---------- One request ----------

  Future<Map<String, dynamic>> _send(String method, String path,
      {Map<String, Object?>? body, bool auth = true}) async {
    final uri = Uri.parse('$baseUrl$path');
    final headers = <String, String>{
      'Accept': 'application/json',
      if (body != null) 'Content-Type': 'application/json',
      if (auth && token != null) 'Authorization': 'Bearer $token',
    };
    final http.Response response;
    try {
      final request = method == 'GET'
          ? _http.get(uri, headers: headers)
          : _http.post(uri, headers: headers, body: body == null ? null : jsonEncode(body));
      response = await request.timeout(_timeout);
    } on TimeoutException {
      throw const ApiException('The server took too long to answer. Please try again.');
    } catch (_) {
      throw const ApiException('Could not reach the server. Check your internet connection.');
    }

    Map<String, dynamic> decoded = const {};
    try {
      final value = jsonDecode(utf8.decode(response.bodyBytes));
      if (value is Map) decoded = value.cast<String, dynamic>();
    } catch (_) {
      // Not JSON (for example an error page from the hosting provider).
    }
    if (response.statusCode >= 200 && response.statusCode < 300) return decoded;

    final message = decoded['error'] is String
        ? decoded['error'] as String
        : 'The server could not do that (error ${response.statusCode}).';
    throw ApiException(message, status: response.statusCode);
  }
}
