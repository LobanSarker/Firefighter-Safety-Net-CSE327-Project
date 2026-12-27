// Models of the app. They are filled from the website's API (GET /api/v1/state/),
// so the app and the website always show the same sites, alerts and incidents.
// Each fromJson() reads the field names written in Web/dashboards/mobile/queries.py.
import 'dart:math' as math;

enum Role { guard, officer, firefighter, owner }

/// "guard" -> Role.guard. Null for roles the app does not have (they use the website).
Role? roleFromKey(String? key) {
  for (final r in Role.values) {
    if (r.name == key) return r;
  }
  return null;
}

/// The signed-in account, as the server describes it.
class AppUser {
  const AppUser({required this.username, required this.name, required this.role, required this.label});
  final String username;
  final String name; // full name, or the username when no name is set
  final Role role;
  final String label; // the role as the website writes it, e.g. "Security guard"

  static AppUser? fromJson(Map<String, dynamic> j) {
    final role = roleFromKey(j['role'] as String?);
    if (role == null) return null;
    return AppUser(
      username: j['username'] as String? ?? '',
      name: j['name'] as String? ?? '',
      role: role,
      label: j['role_label'] as String? ?? '',
    );
  }
}

/// Buttons on the sign-in page that fill in the website's demo accounts
/// (created by `python manage.py setup_demo_accounts`, password demo1234).
class DemoAccount {
  const DemoAccount(this.username, this.label, this.role);
  final String username;
  final String label; // shown on the button, translated
  final Role role;
}

const demoPassword = 'demo1234';

const demoAccounts = <DemoAccount>[
  DemoAccount('guard', 'Security guard', Role.guard),
  DemoAccount('officer', 'Station officer', Role.officer),
  DemoAccount('firefighter', 'Firefighter', Role.firefighter),
  DemoAccount('owner', 'Owner / manager', Role.owner),
];

/// Hide the demo buttons in a real release: flutter build apk --dart-define=SHOW_DEMO_ACCOUNTS=false
const showDemoAccounts = bool.fromEnvironment('SHOW_DEMO_ACCOUNTS', defaultValue: true);

double? _toDouble(Object? v) => v is num ? v.toDouble() : null;
int _toInt(Object? v, [int fallback = 0]) => v is num ? v.toInt() : fallback;
String _text(Object? v) => v is String ? v : '';
List<Map<String, dynamic>> _list(Object? v) =>
    v is List ? v.whereType<Map>().map((m) => m.cast<String, dynamic>()).toList() : const [];

class Zone {
  const Zone(this.name, this.ignition, this.fuel, this.people, this.value,
      {this.critical = false, this.offline = false});
  final String name;
  final int ignition, fuel, people, value; // each scored 1 to 3
  final bool critical; // high-risk zone: its score reached the site's threshold, so it comes first
  final bool offline; // the zone's camera has stopped reporting
  int get total => ignition + fuel + people + value;

  factory Zone.fromJson(Map<String, dynamic> j) => Zone(
        _text(j['name']),
        _toInt(j['ignition'], 1),
        _toInt(j['fuel'], 1),
        _toInt(j['people'], 1),
        _toInt(j['value'], 1),
        critical: j['critical'] == true,
        offline: j['offline'] == true,
      );
}

class Hazard {
  const Hazard(this.material, this.hazardClass, this.quantity, this.zone);
  final String material, hazardClass, quantity, zone;

  factory Hazard.fromJson(Map<String, dynamic> j) =>
      Hazard(_text(j['material']), _text(j['hazard_class']), _text(j['quantity']), _text(j['zone']));
}

/// A camera that uploads its own pictures (the ESP32-CAM). The links are signed by the
/// server and need no sign-in; they stop working after some hours, but every state poll
/// brings fresh ones.
class CameraFeed {
  const CameraFeed({required this.identifier, required this.frameUrl, required this.aiUrl, this.zone = '', this.health = ''});
  final String identifier, frameUrl, aiUrl, zone, health; // health: online, stale or offline

  static CameraFeed? fromJsonOrNull(Object? value) {
    if (value is! Map) return null;
    final j = value.cast<String, dynamic>();
    final frame = _text(j['frame_url']);
    if (frame.isEmpty) return null;
    return CameraFeed(
      identifier: _text(j['identifier']),
      frameUrl: frame,
      aiUrl: _text(j['ai_url']),
      zone: _text(j['zone']),
      health: _text(j['health']),
    );
  }

  static List<CameraFeed> listFrom(Object? value) =>
      [for (final item in _list(value)) ?CameraFeed.fromJsonOrNull(item)];
}

class Site {
  const Site({
    required this.id,
    required this.name,
    required this.type,
    required this.address,
    required this.guardPost,
    required this.lat,
    required this.lng,
    required this.zones,
    required this.hazards,
    this.cameraCount = 0,
    this.reviewedDaysAgo = 0,
    this.reviewOverdue = false,
    this.floorPlanUrl = '',
    this.cameras = const [],
  });
  final int id;
  final String name, type, address, guardPost;
  final double lat, lng;
  final List<Zone> zones;
  final List<Hazard> hazards;
  final int cameraCount; // real AI cameras installed at the site
  final int reviewedDaysAgo; // days since the owner last checked the hazard list
  final bool reviewOverdue; // more than 90 days: the owner should check it
  final String floorPlanUrl; // "" when no floor plan was uploaded
  final List<CameraFeed> cameras; // cameras whose live picture the app can show

  factory Site.fromJson(Map<String, dynamic> j) => Site(
        id: _toInt(j['id']),
        name: _text(j['name']),
        type: _text(j['type']),
        address: _text(j['address']),
        guardPost: _text(j['guard_post']),
        lat: _toDouble(j['lat']) ?? 0,
        lng: _toDouble(j['lng']) ?? 0,
        zones: _list(j['zones']).map(Zone.fromJson).toList(),
        hazards: _list(j['hazards']).map(Hazard.fromJson).toList(),
        cameraCount: _toInt(j['camera_count']),
        reviewedDaysAgo: _toInt(j['hazards_age_days']),
        reviewOverdue: j['hazards_overdue'] == true,
        floorPlanUrl: _text(j['floor_plan_url']),
        cameras: CameraFeed.listFrom(j['cameras']),
      );
}

/// The hazard classes an owner can pick from (the same list as the website's catalogue).
const hazardClasses = [
  'Flammable liquid',
  'Flammable gas',
  'Flammable solid',
  'Oxidizer',
  'Corrosive',
  'Toxic',
  'Water-reactive',
  'Ordinary goods',
];

/// Where an alert is, in the app's words.
///   withControlRoom  the duty operator is still checking it (website)
///   withGuard        the guard's countdown is running
///   sentToStation    an incident is open (or was) at the fire station
///   cancelled        cancelled by the guard, or a false alarm
enum AlertStatus { withControlRoom, withGuard, sentToStation, cancelled }

/// The website's alert status -> the app's AlertStatus.
AlertStatus alertStatusFromServer(String? status) => switch (status) {
      'guard' => AlertStatus.withGuard,
      'escalated' || 'closed' => AlertStatus.sentToStation,
      'cancelled' || 'false_alarm' => AlertStatus.cancelled,
      _ => AlertStatus.withControlRoom, // 'pending', 'monitoring'
    };

class FireAlert {
  FireAlert({
    required this.id,
    required this.siteId,
    required this.site,
    required this.zone,
    this.camera,
    this.nearestCamera,
    this.confidence,
    required this.severity,
    required this.detected,
    required this.status,
    this.note,
    this.deadline,
    this.cameraFeed,
  });

  final int id, siteId;
  final String site, zone;
  final String? camera, nearestCamera; // every alert comes from an AI camera
  final double? confidence; // the camera AI's confidence 0-1
  final String severity; // High, Medium, Low
  final String detected; // time of detection
  AlertStatus status;
  String? note;
  DateTime? deadline; // when the guard's time runs out (the server decides; this is for the clock)
  final CameraFeed? cameraFeed; // live picture from the camera that raised it, if it uploads one

  int get secondsLeft {
    final d = deadline;
    if (d == null) return 0;
    final ms = d.difference(DateTime.now()).inMilliseconds;
    return ms <= 0 ? 0 : (ms / 1000).ceil();
  }

  factory FireAlert.fromJson(Map<String, dynamic> j) {
    final status = alertStatusFromServer(j['status'] as String?);
    final left = _toInt(j['guard_seconds_left']);
    final note = _text(j['note']);
    return FireAlert(
      id: _toInt(j['id']),
      siteId: _toInt(j['site_id']),
      site: _text(j['site']),
      zone: _text(j['zone']),
      camera: j['camera'] as String?,
      nearestCamera: j['nearest_camera'] as String?,
      confidence: _toDouble(j['confidence']),
      severity: _text(j['severity']),
      detected: _text(j['detected']),
      status: status,
      note: note.isEmpty ? null : note,
      deadline: status == AlertStatus.withGuard ? DateTime.now().add(Duration(seconds: left)) : null,
      cameraFeed: CameraFeed.fromJsonOrNull(j['camera_feed']),
    );
  }
}

class IncidentUpdate {
  IncidentUpdate(this.time, this.author, this.text, {this.id = 0, this.acknowledged = false, this.mine = false});
  final int id;
  final String time, author, text;
  final bool acknowledged; // the signed-in user tapped "I have read it" for this update
  final bool mine; // written by the signed-in user

  factory IncidentUpdate.fromJson(Map<String, dynamic> j) => IncidentUpdate(
        _text(j['time']),
        _text(j['author']),
        _text(j['text']),
        id: _toInt(j['id']),
        acknowledged: j['acknowledged'] == true,
        mine: j['mine'] == true,
      );
}

class Incident {
  Incident({
    required this.id,
    required this.site,
    required this.type,
    required this.zone,
    required this.severity,
    required this.spreading,
    required this.startedAt,
    required this.source,
    required this.hazards,
    required this.exits,
    required this.lat,
    required this.lng,
    List<IncidentUpdate>? updates,
    this.closed = false,
    this.outcome,
    this.fromCamera = false,
    this.camera,
    this.confidence,
    this.floorPlanUrl = '',
    this.cameraFeeds = const [],
  }) : updates = updates ?? [];

  final double lat, lng;
  final bool fromCamera; // the incident started from a camera alert
  final String? camera; // the camera that saw it, if any
  final double? confidence; // the AI's confidence, if a camera saw it
  final String floorPlanUrl; // "" when the site has no uploaded floor plan
  final List<CameraFeed> cameraFeeds; // live pictures from the site's cameras, the alert's camera first

  /// The newest update from someone else that the signed-in user has not read yet.
  IncidentUpdate? get unreadBriefing {
    for (final u in updates) {
      if (!u.mine) return u.acknowledged ? null : u;
    }
    return null;
  }

  final int id;
  final String site, type, zone, severity, source, exits;
  final bool spreading;
  final DateTime startedAt;
  final List<Hazard> hazards;
  final List<IncidentUpdate> updates; // newest first
  bool closed;
  String? outcome;

  int get minutesSince => DateTime.now().difference(startedAt).inMinutes;

  factory Incident.fromJson(Map<String, dynamic> j) => Incident(
        id: _toInt(j['id']),
        site: _text(j['site']),
        type: _text(j['type']),
        zone: _text(j['zone']),
        severity: _text(j['severity']),
        spreading: j['spreading'] == true,
        startedAt: DateTime.tryParse(_text(j['started_at']))?.toLocal() ?? DateTime.now(),
        source: _text(j['source']),
        exits: _text(j['exits']),
        lat: _toDouble(j['lat']) ?? 0,
        lng: _toDouble(j['lng']) ?? 0,
        hazards: _list(j['hazards']).map(Hazard.fromJson).toList(),
        updates: _list(j['updates']).map(IncidentUpdate.fromJson).toList(),
        closed: j['closed'] == true,
        outcome: j['outcome'] as String?,
        fromCamera: j['has_alert'] == true,
        camera: j['camera'] as String?,
        confidence: _toDouble(j['confidence']),
        floorPlanUrl: _text(j['floor_plan_url']),
        cameraFeeds: CameraFeed.listFrom(j['camera_feeds']),
      );
}

class Team {
  Team(this.id, this.name, this.members, this.incidentId);
  final int id;
  final String name;
  final int members;
  int? incidentId; // null = free

  factory Team.fromJson(Map<String, dynamic> j) =>
      Team(_toInt(j['id']), _text(j['name']), _toInt(j['members']), j['incident'] is num ? _toInt(j['incident']) : null);
}

/// The fire station a station officer or firefighter works at.
class Station {
  const Station({required this.name, required this.code, required this.lat, required this.lng});
  final String name, code;
  final double lat, lng;

  static const unknown = Station(name: 'Fire station', code: '', lat: 23.7189, lng: 90.388);

  factory Station.fromJson(Map<String, dynamic> j) => Station(
        name: _text(j['name']),
        code: _text(j['code']),
        lat: _toDouble(j['lat']) ?? unknown.lat,
        lng: _toDouble(j['lng']) ?? unknown.lng,
      );
}

/// What the closing sheet shows -> the outcome code the website stores.
const outcomeCodes = {
  'Contained': 'contained',
  'Resolved': 'resolved',
  'No fire found': 'no_fire',
  'Transferred': 'transferred',
};

/// Straight-line distance in km between two map points.
double distanceKm(double lat1, double lng1, double lat2, double lng2) {
  const earth = 6371.0;
  double rad(double d) => d * math.pi / 180;
  final dLat = rad(lat2 - lat1), dLng = rad(lng2 - lng1);
  final a = math.sin(dLat / 2) * math.sin(dLat / 2) +
      math.cos(rad(lat1)) * math.cos(rad(lat2)) * math.sin(dLng / 2) * math.sin(dLng / 2);
  return earth * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a));
}

/// Rough driving time in Dhaka traffic: about 18 km/h, plus 2 minutes to leave the station.
int etaMinutes(double km) => (km / 18 * 60).ceil() + 2;

/// One chat message between a site and its fire station.
class ChatMessage {
  const ChatMessage({
    required this.id,
    required this.body,
    required this.author,
    required this.fromStation,
    required this.mine,
    required this.time,
  });
  final int id;
  final String body, author;
  final bool fromStation; // written by a station officer (else by a guard or owner)
  final bool mine; // written by the signed-in user
  final String time; // e.g. "15 Dec, 14:05", already in the server's time zone

  factory ChatMessage.fromJson(Map<String, dynamic> j) => ChatMessage(
        id: _toInt(j['id']),
        body: _text(j['body']),
        author: _text(j['author']),
        fromStation: j['side'] == 'station',
        mine: j['mine'] == true,
        time: _text(j['time']),
      );
}

/// The conversation about one site: its guards and owners <-> its nearest fire station.
class ChatThread {
  const ChatThread({
    required this.siteId,
    required this.site,
    required this.address,
    required this.station,
    required this.waiting,
    required this.messages,
  });
  final int siteId;
  final String site, address, station;
  final bool waiting; // the other side wrote last
  final List<ChatMessage> messages; // oldest first

  ChatMessage? get last => messages.isEmpty ? null : messages.last;

  factory ChatThread.fromJson(Map<String, dynamic> j) => ChatThread(
        siteId: _toInt(j['site_id']),
        site: _text(j['site']),
        address: _text(j['address']),
        station: _text(j['station']),
        waiting: j['waiting'] == true,
        messages: _list(j['messages']).map(ChatMessage.fromJson).toList(),
      );
}
