// The app's state in one place: who is signed in, theme, language, and the
// alerts/incidents/teams that the buttons change.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'data.dart';
import 'strings.dart';

class AppState extends ChangeNotifier {
  AppState() {
    _load();
    // Once a second: run the guard countdowns and move expired alerts up.
    _ticker = Timer.periodic(const Duration(seconds: 1), (_) => _tick());
  }

  late final Timer _ticker;

  ThemeMode themeMode = ThemeMode.light;
  bool bangla = false;
  DemoUser? user;

  late List<Site> sites;
  late List<FireAlert> alerts;
  late List<Incident> incidents;
  late List<Team> teams;
  int _nextIncidentId = 600;

  void _load() {
    sites = sampleSites();
    alerts = sampleAlerts();
    incidents = sampleIncidents();
    teams = sampleTeams();
    _nextIncidentId = 600;
  }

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

  /// Returns an error message, or null when signed in.
  String? login(String username, String password) {
    final name = username.trim().toLowerCase();
    if (name.isEmpty || password.isEmpty) return 'Enter your username and password.';
    final match = demoUsers.where((u) => u.username == name);
    if (match.isEmpty || password != demoPassword) return 'Wrong username or password.';
    user = match.first;
    _startGuardTimers(onlyNew: true);
    notifyListeners();
    return null;
  }

  void logout() {
    user = null;
    notifyListeners();
  }

  /// Put every sample record back the way it started, with fresh countdowns.
  void resetDemo() {
    _load();
    _startGuardTimers(onlyNew: false);
    notifyListeners();
  }

  void _startGuardTimers({required bool onlyNew}) {
    final end = DateTime.now().add(const Duration(seconds: guardSeconds));
    for (final a in alerts) {
      if (a.status == AlertStatus.withGuard && (!onlyNew || a.deadline == null)) {
        a.deadline = end;
      }
    }
  }

  void _tick() {
    var running = false;
    for (final a in alerts) {
      if (a.status == AlertStatus.withGuard && a.deadline != null) {
        running = true;
        if (a.secondsLeft == 0) _escalate(a, 'Guard did not respond in 60 s');
      }
    }
    if (running) notifyListeners();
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

  void cancelAlert(FireAlert a, String reason) {
    a.status = AlertStatus.cancelled;
    a.deadline = null;
    a.note = reason;
    notifyListeners();
  }

  void confirmFire(FireAlert a) {
    _escalate(a, 'Guard confirmed fire');
    notifyListeners();
  }

  void ownerEscalate(FireAlert a) {
    _escalate(a, 'Owner pressed Emergency escalate');
    notifyListeners();
  }

  /// Send an alert to the fire station: it becomes a new incident there.
  void _escalate(FireAlert a, String source) {
    a.status = AlertStatus.sentToStation;
    a.deadline = null;
    a.note = source;
    final site = siteById(a.siteId);
    incidents.insert(
      0,
      Incident(
        id: _nextIncidentId++,
        site: a.site,
        type: site?.type ?? '',
        zone: a.zone,
        severity: a.severity,
        spreading: false,
        startedAt: DateTime.now(),
        source: source,
        exits: site?.guardPost ?? '',
        lat: site?.lat ?? station.lat,
        lng: site?.lng ?? station.lng,
        temp: a.temp,
        camera: a.camera,
        confidence: a.confidence,
        hazards: site?.hazards.where((h) => h.zone == a.zone).toList() ?? const [],
      ),
    );
  }

  // ---------- Owner: hazard profile ----------

  void addHazard(Site site, Hazard hazard) {
    site.hazards.add(hazard);
    site.reviewedAt = DateTime.now(); // adding to the list counts as checking it
    notifyListeners();
  }

  void markReviewed(Site site) {
    site.reviewedAt = DateTime.now();
    notifyListeners();
  }

  // ---------- Incidents ----------

  List<Incident> get activeIncidents => incidents.where((i) => !i.closed).toList();

  Incident? incidentById(int id) {
    for (final i in incidents) {
      if (i.id == id) return i;
    }
    return null;
  }

  List<Team> teamsFor(Incident i) => teams.where((t) => t.incidentId == i.id).toList();

  /// The team of the signed-in firefighter, or null for everyone else.
  String? get myTeam => user?.team;

  /// Officers see every incident; a firefighter sees only the ones their team is sent to.
  List<Incident> get visibleIncidents {
    final team = myTeam;
    if (team == null) return activeIncidents;
    return activeIncidents.where((i) => teamsFor(i).any((t) => t.name == team)).toList();
  }

  void acknowledge(Incident incident) {
    final team = myTeam;
    if (team == null || incident.acknowledgedBy.contains(team)) return;
    incident.acknowledgedBy.add(team);
    incident.updates.insert(0, IncidentUpdate(_clock(), team, 'Briefing received. On our way.'));
    notifyListeners();
  }

  void assignTeams(Incident incident, Set<String> names) {
    for (final t in teams) {
      if (names.contains(t.name)) {
        t.incidentId = incident.id;
      } else if (t.incidentId == incident.id) {
        t.incidentId = null;
      }
    }
    final list = names.isEmpty ? '-' : (names.toList()..sort()).join(', ');
    incident.updates.insert(0, IncidentUpdate(_clock(), 'Station officer', 'Teams assigned: $list'));
    notifyListeners();
  }

  void postUpdate(Incident incident, String text) {
    incident.updates.insert(0, IncidentUpdate(_clock(), myTeam ?? user?.label ?? '', text));
    notifyListeners();
  }

  void closeIncident(Incident incident, String outcome) {
    incident.closed = true;
    incident.outcome = outcome;
    for (final t in teams) {
      if (t.incidentId == incident.id) t.incidentId = null;
    }
    notifyListeners();
  }

  String _clock() {
    final t = DateTime.now();
    return '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';
  }

  @override
  void dispose() {
    _ticker.cancel();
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
