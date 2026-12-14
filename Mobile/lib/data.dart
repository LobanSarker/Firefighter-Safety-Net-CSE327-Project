// Models and sample data. The same sites, alerts and incidents as the website's
// demo data, so both show the same story. Later these come from Fuad's backend.
import 'dart:math' as math;

enum Role { guard, officer, firefighter, owner }

class DemoUser {
  const DemoUser(this.username, this.label, this.role, {this.team});
  final String username;
  final String label; // shown under the screen title, translated
  final Role role;
  final String? team; // firefighters belong to one team
}

const demoPassword = 'demo1234';

const demoUsers = <DemoUser>[
  DemoUser('guard', 'Security guard', Role.guard),
  DemoUser('officer', 'Station officer', Role.officer),
  DemoUser('firefighter', 'Firefighter', Role.firefighter, team: 'Team A'),
  DemoUser('owner', 'Owner / manager', Role.owner),
];

/// Seconds a guard gets to check an alert before it goes up the chain.
const guardSeconds = 60;

class Zone {
  const Zone(this.name, this.ignition, this.fuel, this.people, this.value, this.temp,
      {this.critical = false});
  final String name;
  final int ignition, fuel, people, value; // each scored 1 to 3
  final double? temp; // latest heat-sensor reading, null if none
  final bool critical; // critical point = camera + heat sensor
  int get total => ignition + fuel + people + value;
}

class Hazard {
  const Hazard(this.material, this.hazardClass, this.quantity, this.zone);
  final String material, hazardClass, quantity, zone;
}

class Site {
  Site({
    required this.id,
    required this.name,
    required this.type,
    required this.address,
    required this.guardPost,
    required this.lat,
    required this.lng,
    required this.zones,
    required this.hazards,
    required this.reviewedAt,
  });
  final int id;
  final String name, type, address, guardPost;
  final double lat, lng;
  final List<Zone> zones;
  final List<Hazard> hazards; // the owner can add to this
  DateTime reviewedAt; // when the owner last checked the hazard list

  int get reviewedDaysAgo => DateTime.now().difference(reviewedAt).inDays;
  bool get reviewOverdue => reviewedDaysAgo > 90;
}

/// The hazard classes an owner can pick from (same as the admin's catalogue).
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

enum AlertStatus { withGuard, sentToStation, cancelled }

class FireAlert {
  FireAlert({
    required this.id,
    required this.siteId,
    required this.site,
    required this.zone,
    this.camera,
    this.nearestCamera,
    required this.temp,
    required this.trend,
    this.confidence,
    required this.severity,
    required this.detected,
    required this.status,
    this.note,
  });

  final int id, siteId;
  final String site, zone;
  final String? camera, nearestCamera;
  final double temp;
  final String trend;
  final double? confidence; // AI confidence 0-1, null for heat-only alerts
  final String severity; // High, Medium, Low
  final String detected; // time of detection
  AlertStatus status;
  String? note;
  DateTime? deadline; // when the guard's time runs out

  int get secondsLeft {
    final d = deadline;
    if (d == null) return 0;
    final ms = d.difference(DateTime.now()).inMilliseconds;
    return ms <= 0 ? 0 : (ms / 1000).ceil();
  }
}

class IncidentUpdate {
  IncidentUpdate(this.time, this.author, this.text);
  final String time, author, text;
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
    required this.temp,
    this.camera,
    this.confidence,
    List<IncidentUpdate>? updates,
  }) : updates = updates ?? [];

  final double lat, lng;
  final double temp; // latest temperature at the fire
  final String? camera; // camera that saw it, if any
  final double? confidence; // AI confidence, if a camera saw it
  final Set<String> acknowledgedBy = {}; // teams that confirmed the briefing

  final int id;
  final String site, type, zone, severity, source, exits;
  final bool spreading;
  final DateTime startedAt;
  final List<Hazard> hazards;
  final List<IncidentUpdate> updates; // newest first
  bool closed = false;
  String? outcome;

  int get minutesSince => DateTime.now().difference(startedAt).inMinutes;
}

class Team {
  Team(this.name, this.members, this.incidentId);
  final String name;
  final int members;
  int? incidentId; // null = free
}

const station = (name: 'Lalbagh Fire Station', code: 'Station 07', lat: 23.7189, lng: 90.388);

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

/// Temperature readings for the last 5 minutes, rebuilt from the current value and trend.
List<double> trendSeries(double temp, String trend) {
  final m = RegExp(r'[+-]?\d+(\.\d+)?').firstMatch(trend);
  final rate = m == null ? 0.0 : double.parse(m[0]!);
  return [for (var i = 0; i <= 10; i++) temp - rate * (10 - i) / 2 + math.sin(i * 1.7) * 0.6];
}

List<Site> sampleSites() {
  final now = DateTime.now();
  return [
  Site(
    id: 1,
    name: 'Sunrise School (sample)',
    type: 'School',
    address: 'Road 7, Dhanmondi, Dhaka',
    guardPost: 'Main gate',
    reviewedAt: now.subtract(const Duration(days: 103)),
    lat: 23.7465,
    lng: 90.376,
    zones: [
      Zone('Main entrance & staircase', 2, 1, 3, 3, 29.5, critical: true),
      Zone('Electrical room', 3, 2, 1, 3, 33.0, critical: true),
      Zone('Generator room', 3, 3, 1, 2, 35.2, critical: true),
      Zone('Science lab & chemical store', 2, 3, 2, 2, 61.4, critical: true),
      Zone('Canteen kitchen', 3, 3, 2, 2, 31.8, critical: true),
      Zone('Computer lab', 2, 1, 2, 3, 28.9),
      Zone('Library', 1, 2, 2, 2, 27.6),
      Zone('Classroom 1', 1, 1, 3, 1, 28.1),
      Zone('Classroom 2', 1, 1, 3, 1, 28.4),
      Zone('Classroom 3', 1, 1, 3, 1, 44.7),
      Zone('Staff room', 1, 1, 1, 2, 27.9),
      Zone('Storeroom', 1, 2, 1, 1, 27.2),
    ],
    hazards: [
      Hazard('Ethanol', 'Flammable liquid', '10 L', 'Science lab & chemical store'),
      Hazard('Hydrochloric acid', 'Corrosive', '5 L', 'Science lab & chemical store'),
      Hazard('LPG cylinder', 'Flammable gas', '2 × 12 kg', 'Canteen kitchen'),
      Hazard('Diesel', 'Flammable liquid', '60 L', 'Generator room'),
    ],
  ),
  Site(
    id: 2,
    name: 'Karim Traders Godown',
    type: 'Warehouse',
    address: 'Chawkbazar, Old Dhaka',
    guardPost: 'Loading bay gate',
    reviewedAt: now.subtract(const Duration(days: 21)),
    lat: 23.7178,
    lng: 90.3967,
    zones: [
      Zone('Chemical storage zone', 2, 3, 1, 3, 118.0, critical: true),
      Zone('Forklift charging area', 3, 2, 1, 3, 46.4, critical: true),
      Zone('Electrical panel & generator', 3, 2, 1, 3, 34.0, critical: true),
      Zone('Loading bay', 2, 2, 2, 3, 33.6, critical: true),
      Zone('Racking aisles', 1, 2, 1, 2, 31.3),
      Zone('Packing area', 1, 2, 2, 1, 29.8),
      Zone('Office', 1, 1, 1, 1, 27.5),
    ],
    hazards: [
      Hazard('Hydrogen peroxide', 'Oxidizer', '~20 drums', 'Chemical storage zone'),
      Hazard('Paint thinner', 'Flammable liquid', '~40 L', 'Chemical storage zone'),
      Hazard('Lead-acid batteries', 'Corrosive', '6 units', 'Forklift charging area'),
    ],
  ),
  Site(
    id: 3,
    name: 'Karim General Store',
    type: 'Grocery store',
    address: 'Moulvibazar, Old Dhaka',
    guardPost: 'Front shutter',
    reviewedAt: now.subtract(const Duration(days: 64)),
    lat: 23.716,
    lng: 90.402,
    zones: [
      Zone('Electrical panel & fridge compressors', 3, 2, 1, 3, 34.8, critical: true),
      Zone('LPG cylinder / cooking area', 3, 3, 1, 2, 72.5, critical: true),
      Zone('Back storeroom (oil, aerosols, matches)', 1, 3, 1, 2, 31.2, critical: true),
      Zone('Sales aisles', 1, 2, 3, 2, 29.4),
      Zone('Checkout counter', 2, 1, 2, 1, 29.0),
      Zone('Small office', 1, 1, 1, 1, null),
    ],
    hazards: [
      Hazard('LPG cylinders', 'Flammable gas', '3 × 12 kg', 'LPG cylinder / cooking area'),
      Hazard('Soybean oil', 'Flammable liquid', '~200 L', 'Back storeroom (oil, aerosols, matches)'),
      Hazard('Aerosol sprays', 'Flammable gas', '~150 cans', 'Back storeroom (oil, aerosols, matches)'),
    ],
  ),
  ];
}

List<FireAlert> sampleAlerts() => [
      FireAlert(
        id: 104,
        siteId: 3,
        site: 'Karim General Store',
        zone: 'LPG cylinder / cooking area',
        camera: 'CAM-LPG-01',
        temp: 72.5,
        trend: '+7.2 °C / min',
        confidence: 0.86,
        severity: 'High',
        detected: '17:41:30',
        status: AlertStatus.withGuard,
      ),
      FireAlert(
        id: 102,
        siteId: 1,
        site: 'Sunrise School (sample)',
        zone: 'Classroom 3',
        nearestCamera: 'CAM-STAIR-01',
        temp: 44.7,
        trend: '+6.1 °C / min',
        severity: 'Medium',
        detected: '17:42:40',
        status: AlertStatus.withGuard,
      ),
      FireAlert(
        id: 97,
        siteId: 2,
        site: 'Karim Traders Godown',
        zone: 'Chemical storage zone',
        camera: 'CAM-CHEM-01',
        temp: 118.0,
        trend: '+14 °C / min',
        confidence: 0.94,
        severity: 'High',
        detected: '17:36:12',
        status: AlertStatus.sentToStation,
        note: 'Control room confirmed',
      ),
      FireAlert(
        id: 98,
        siteId: 2,
        site: 'Karim Traders Godown',
        zone: 'Packing area',
        camera: 'CAM-PACK-01',
        temp: 29.8,
        trend: 'stable',
        confidence: 0.47,
        severity: 'Low',
        detected: '16:10:31',
        status: AlertStatus.cancelled,
        note: 'Sunlight or reflection',
      ),
    ];

List<Incident> sampleIncidents() {
  final now = DateTime.now();
  return [
    Incident(
      id: 501,
      site: 'Karim Traders Godown',
      type: 'Chemical godown',
      zone: 'Chemical storage zone',
      severity: 'High',
      spreading: true,
      startedAt: now.subtract(const Duration(minutes: 6)),
      source: 'Control room confirmed',
      exits: 'Loading bay gate (south), side door (east)',
      temp: 118.0,
      camera: 'CAM-CHEM-01',
      confidence: 0.94,
      lat: 23.7178,
      lng: 90.3967,
      hazards: const [
        Hazard('Hydrogen peroxide', 'Oxidizer', '~20 drums', 'Chemical storage zone'),
        Hazard('Paint thinner', 'Flammable liquid', '~40 L', 'Chemical storage zone'),
        Hazard('Lead-acid batteries', 'Corrosive', '6 units', 'Forklift charging area'),
      ],
      updates: [
        IncidentUpdate('17:40', 'Team A', 'On scene. Heavy smoke from the chemical storage zone.'),
        IncidentUpdate('17:37', 'Station officer', 'Team A and Team B sent.'),
      ],
    ),
    Incident(
      id: 502,
      site: 'Rahim Textiles',
      type: 'Textile shop',
      zone: 'Fabric store, 2nd floor',
      severity: 'Medium',
      spreading: false,
      startedAt: now.subtract(const Duration(minutes: 14)),
      source: 'Guard did not respond in 60 s',
      exits: 'Front stairs (Bangabazar lane), roof door',
      temp: 64.0,
      lat: 23.7226,
      lng: 90.4105,
      hazards: const [
        Hazard('Cotton and synthetic fabric', 'Ordinary goods', '~3 tonnes', 'Fabric store, 2nd floor'),
      ],
    ),
    Incident(
      id: 503,
      site: 'Meghna Warehouse',
      type: 'Warehouse',
      zone: 'Zone B',
      severity: 'Medium',
      spreading: false,
      startedAt: now.subtract(const Duration(minutes: 21)),
      source: 'Control room confirmed',
      exits: 'Main gate (north), truck ramp (west)',
      temp: 58.5,
      camera: 'CAM-ZONEB-01',
      confidence: 0.77,
      lat: 23.7105,
      lng: 90.3815,
      hazards: const [
        Hazard('LPG cylinders', 'Flammable gas', '~60 × 12 kg', 'Zone B'),
      ],
    ),
    Incident(
      id: 504,
      site: 'Islambagh Plastic Godown',
      type: 'Plastic godown',
      zone: 'Ground floor store',
      severity: 'High',
      spreading: false,
      startedAt: now.subtract(const Duration(minutes: 1)),
      source: 'Owner pressed Emergency escalate',
      exits: 'Shutter on Islambagh Road only',
      temp: 96.0,
      camera: 'CAM-STORE-01',
      confidence: 0.9,
      lat: 23.7152,
      lng: 90.3832,
      hazards: const [
        Hazard('Plastic granules', 'Flammable solid', '~8 tonnes', 'Ground floor store'),
        Hazard('Diesel', 'Flammable liquid', '40 L', 'Generator corner'),
      ],
    ),
  ];
}

List<Team> sampleTeams() => [
      Team('Team A', 5, 501),
      Team('Team B', 4, 501),
      Team('Team C', 5, 502),
      Team('Team D', 4, 503),
      Team('Team E', 5, null),
      Team('Team F', 4, null),
    ];
