// The app's state in one place: who is signed in, theme, language, and the
// sites/alerts/incidents/teams loaded from the website.
//
// The website is the single source of truth. Every few seconds the app asks for the
// latest state (GET /api/v1/state/); every button sends its change to the website and
// then reloads. So a change made on the website shows here within a few seconds, and
// a change made here shows on the website at once.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'data.dart';
import 'strings.dart';
import 'token_store.dart';

class AppState extends ChangeNotifier {
  AppState({ApiClient? api, TokenStore? tokens})
      : api = api ?? ApiClient(),
        _tokens = tokens ?? SecureTokenStore() {
    // Once a second: redraw running guard countdowns.
    _ticker = Timer.periodic(const Duration(seconds: 1), (_) => _tick());
  }

  final ApiClient api;
  final TokenStore _tokens;
  late final Timer _ticker;
  Timer? _poller;

  /// How often the app asks the website for changes while someone is signed in.
  static const pollEvery = Duration(seconds: 5);

  ThemeMode themeMode = ThemeMode.light;
  bool bangla = false;

  AppUser? user;

  /// True while a saved sign-in is being checked at start-up.
  bool restoring = false;

  /// Set when the last refresh failed (no internet, server down). The screens keep
  /// showing the last data they had and a small banner explains why.
  String? connectionError;

  /// Shown on the sign-in page after the server ended the session.
  String? signedOutReason;

  List<Site> sites = [];
  List<FireAlert> alerts = [];
  List<Incident> incidents = [];
  List<Team> teams = [];
  Station station = Station.unknown;

  /// Chat conversations (guards, owners and station officers only).
  List<ChatThread> chats = [];

  // ---------- Settings ----------

  void toggleTheme() {
    themeMode = themeMode == ThemeMode.dark ? ThemeMode.light : ThemeMode.dark;
    notifyListeners();
  }

  void toggleLanguage() {
    bangla = !bangla;
    notifyListeners();
  }

  // ---------- Sign in ----------

  /// At start-up: if a token was saved, check it with the server and carry on signed in.
  Future<void> restoreSession() async {
    final saved = await _tokens.read();
    if (saved == null) return;
    restoring = true;
    notifyListeners();
    api.token = saved;
    try {
      await refresh(throwErrors: true);
      if (user != null) _startPolling();
    } on ApiException catch (e) {
      // Offline at start-up: keep the token and try again with the next refresh.
      if (!e.signedOut) {
        connectionError = e.message;
        _startPolling();
      }
    } finally {
      restoring = false;
      notifyListeners();
    }
  }

  /// Returns an error message, or null when signed in.
  Future<String?> login(String username, String password) async {
    final name = username.trim();
    if (name.isEmpty || password.isEmpty) return 'Enter your username and password.';
    try {
      final (token, userJson) = await api.login(name, password, device: 'Mobile app');
      final signedIn = AppUser.fromJson(userJson);
      if (signedIn == null) {
        await _forgetSession();
        return 'This account works on the website only.';
      }
      await _tokens.write(token);
      user = signedIn;
      signedOutReason = null;
      await refresh(); // a failure here only shows the "offline" banner
      if (user != null) _startPolling();
      return null;
    } on ApiException catch (e) {
      return e.message;
    }
  }

  Future<void> logout() async {
    try {
      await api.logout(); // tell the server to forget this phone's token
    } on ApiException {
      // Offline: the token is still removed from this phone below.
    }
    await _forgetSession();
  }

  Future<void> _forgetSession() async {
    _poller?.cancel();
    _poller = null;
    api.token = null;
    await _tokens.clear();
    user = null;
    connectionError = null;
    sites = [];
    alerts = [];
    incidents = [];
    teams = [];
    station = Station.unknown;
    chats = [];
    notifyListeners();
  }

  void _startPolling() {
    _poller?.cancel();
    _poller = Timer.periodic(pollEvery, (_) => refresh());
  }

  // ---------- Loading from the website ----------

  bool _refreshing = false;

  /// Load the latest state. Errors go to [connectionError] unless [throwErrors] is set.
  /// A refused token (401) signs the user out.
  Future<void> refresh({bool throwErrors = false}) async {
    if (_refreshing || api.token == null) return;
    _refreshing = true;
    try {
      _apply(await api.state());
      connectionError = null;
    } on ApiException catch (e) {
      if (e.signedOut || e.status == 403) {
        signedOutReason = e.status == 403 ? e.message : 'Your sign-in has expired. Please sign in again.';
        await _forgetSession();
      } else {
        connectionError = e.message;
      }
      if (throwErrors) rethrow;
    } finally {
      _refreshing = false;
      notifyListeners();
    }
  }

  List<Map<String, dynamic>> _rows(Object? v) =>
      v is List ? v.whereType<Map>().map((m) => m.cast<String, dynamic>()).toList() : const [];

  void _apply(Map<String, dynamic> state) {
    final userJson = state['user'];
    if (userJson is Map) user = AppUser.fromJson(userJson.cast<String, dynamic>()) ?? user;
    sites = _rows(state['sites']).map(Site.fromJson).toList();
    alerts = _rows(state['alerts']).map(FireAlert.fromJson).toList();
    incidents = _rows(state['incidents']).map(Incident.fromJson).toList();
    teams = _rows(state['teams']).map(Team.fromJson).toList();
    final stationJson = state['station'];
    station = stationJson is Map ? Station.fromJson(stationJson.cast<String, dynamic>()) : Station.unknown;
    chats = _rows(state['chats']).map(ChatThread.fromJson).toList();
  }

  void _tick() {
    if (alerts.any((a) => a.status == AlertStatus.withGuard && a.deadline != null)) notifyListeners();
  }

  /// Send one change to the website, then reload. Returns an error message, or null.
  Future<String?> _send(Future<void> Function() request) async {
    try {
      await request();
    } on ApiException catch (e) {
      if (e.signedOut) await refresh(); // signs out with a message
      return e.message;
    }
    await refresh();
    return null;
  }

  // ---------- Alerts ----------

  Site? siteById(int id) {
    for (final s in sites) {
      if (s.id == id) return s;
    }
    return null;
  }

  List<FireAlert> get guardAlerts =>
      alerts.where((a) => a.status == AlertStatus.withGuard).toList();

  /// The guard says it is not a fire. [reason] is saved as the alert's note.
  Future<String?> cancelAlert(FireAlert a, String reason) =>
      _send(() => api.alertAction(a.id, 'cancel', note: reason));

  /// The guard reports a real fire: an incident opens at the nearest fire station.
  Future<String?> confirmFire(FireAlert a) => _send(() => api.alertAction(a.id, 'guard_confirm'));

  /// The owner's emergency button: an incident opens at the nearest fire station.
  Future<String?> ownerEscalate(FireAlert a) => _send(() => api.alertAction(a.id, 'owner_escalate'));

  // ---------- Incidents ----------

  List<Incident> get activeIncidents => incidents.where((i) => !i.closed).toList();

  Incident? incidentById(int id) {
    for (final i in incidents) {
      if (i.id == id) return i;
    }
    return null;
  }

  List<Team> teamsFor(Incident i) => teams.where((t) => t.incidentId == i.id).toList();

  /// Make exactly these teams (by name) work on the incident.
  Future<String?> assignTeams(Incident incident, Set<String> names) {
    final ids = [for (final t in teams) if (names.contains(t.name)) t.id];
    return _send(() => api.assignTeams(incident.id, ids));
  }

  Future<String?> postUpdate(Incident incident, String text) =>
      _send(() => api.postUpdate(incident.id, text));

  /// The firefighter confirms they have read the latest briefing for this incident.
  Future<String?> acknowledgeBriefing(Incident incident) {
    final update = incident.unreadBriefing;
    if (update == null) return Future.value(null);
    return _send(() => api.acknowledgeUpdate(update.id));
  }

  /// [outcome] is the label from the closing sheet, e.g. "Contained".
  Future<String?> closeIncident(Incident incident, String outcome) =>
      _send(() => api.closeIncident(incident.id, outcomeCodes[outcome] ?? 'other'));

  // ---------- Owner: hazard list ----------

  Future<String?> addHazard(Site site, Hazard hazard) => _send(() => api.addHazard(
        site.id,
        material: hazard.material,
        hazardClass: hazard.hazardClass,
        quantity: hazard.quantity,
        zone: hazard.zone,
      ));

  Future<String?> markReviewed(Site site) => _send(() => api.markReviewed(site.id));

  // ---------- Chat ----------

  ChatThread? chatFor(int siteId) {
    for (final c in chats) {
      if (c.siteId == siteId) return c;
    }
    return null;
  }

  /// Conversations where the other side wrote last (shown as a badge on the tab).
  int get waitingChats => chats.where((c) => c.waiting).length;

  Future<String?> sendChatMessage(int siteId, String text) =>
      _send(() => api.sendChatMessage(siteId, text));

  @override
  void dispose() {
    _ticker.cancel();
    _poller?.cancel();
    super.dispose();
  }
}

/// Makes the AppState reachable from any screen, and rebuilds screens when it changes.
class AppScope extends InheritedNotifier<AppState> {
  const AppScope({super.key, required AppState state, required super.child})
      : super(notifier: state);
}

extension AppContext on BuildContext {
  /// Use inside build(): the screen rebuilds when the state changes.
  AppState get app => dependOnInheritedWidgetOfExactType<AppScope>()!.notifier!;

  /// Use inside button callbacks.
  AppState get appRead => getInheritedWidgetOfExactType<AppScope>()!.notifier!;

  /// Translate a sentence. {name} placeholders are filled from [args].
  String t(String en, [Map<String, Object>? args]) => tr(app.bangla, en, args);

  /// Same as t(), for use inside button callbacks.
  String tRead(String en, [Map<String, Object>? args]) => tr(appRead.bangla, en, args);

  /// A number in the current language's digits.
  String n(Object value) => app.bangla ? bnDigits('$value') : '$value';
}

/// Show a short message at the bottom of the screen (used after a button fails).
void showMessage(BuildContext context, String text) {
  ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(context.tRead(text))));
}
