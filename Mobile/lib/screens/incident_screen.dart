// One incident: header with time/distance, route, briefing (hazards), teams,
// and the update timeline.
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../app_state.dart';
import '../data.dart';
import '../theme.dart';
import '../widgets.dart';

class IncidentScreen extends StatefulWidget {
  const IncidentScreen({super.key, required this.incidentId});
  final int incidentId;

  @override
  State<IncidentScreen> createState() => _IncidentScreenState();
}

class _IncidentScreenState extends State<IncidentScreen> {
  final _update = TextEditingController();

  static const _outcomes = [
    ('Contained', Icons.shield_outlined),
    ('Resolved', Icons.task_alt),
    ('No fire found', Icons.search_off),
    ('Transferred', Icons.swap_horiz),
  ];

  @override
  void dispose() {
    _update.dispose();
    super.dispose();
  }

  /// Opens Google Maps with driving directions to the incident.
  Future<void> _navigate(Incident incident) async {
    final url = Uri.parse(
      'https://www.google.com/maps/dir/?api=1&destination=${incident.lat},${incident.lng}&travelmode=driving',
    );
    final ok = await launchUrl(url, mode: LaunchMode.externalApplication);
    if (!ok && mounted) showMessage(context, 'Could not open the map.');
  }

  /// "I have read it": a read receipt on the newest briefing from the station.
  Future<void> _acknowledge(Incident incident) async {
    final error = await context.appRead.acknowledgeBriefing(incident);
    if (error != null && mounted) showMessage(context, error);
  }

  Future<void> _send(Incident incident) async {
    final text = _update.text.trim();
    if (text.isEmpty) return;
    FocusScope.of(context).unfocus();
    final error = await context.appRead.postUpdate(incident, text);
    if (!mounted) return;
    if (error == null) {
      _update.clear(); // keep the text when sending failed, so it can be sent again
    } else {
      showMessage(context, error);
    }
  }

  Future<void> _assign(Incident incident) async {
    final app = context.appRead;
    final chosen = {for (final t in app.teamsFor(incident)) t.name};
    final result = await showModalBottomSheet<Set<String>>(
      context: context,
      showDragHandle: true,
      builder: (sheetContext) => StatefulBuilder(
        builder: (sheetContext, setSheet) {
          final p = Palette.of(sheetContext);
          // Teams that are free, or already on this incident.
          final options = app.teams.where((t) => t.incidentId == null || t.incidentId == incident.id).toList();
          return SafeArea(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(sheetContext.t('Assign teams'),
                      style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
                  Text(sheetContext.t('Only free teams are shown.'), style: TextStyle(color: p.muted)),
                  const SizedBox(height: 8),
                  for (final t in options)
                    CheckboxListTile(
                      contentPadding: EdgeInsets.zero,
                      value: chosen.contains(t.name),
                      secondary: IconBadge(Icons.groups, p.navy),
                      title: Text(sheetContext.t(t.name), style: const TextStyle(fontWeight: FontWeight.w700)),
                      subtitle: Text(sheetContext.t('{n} firefighters', {'n': t.members})),
                      onChanged: (on) => setSheet(() {
                        if (on == true) {
                          chosen.add(t.name);
                        } else {
                          chosen.remove(t.name);
                        }
                      }),
                    ),
                  const SizedBox(height: 8),
                  SizedBox(
                    height: 50,
                    child: FilledButton.icon(
                      onPressed: () => Navigator.pop(sheetContext, chosen),
                      icon: const Icon(Icons.send),
                      label: Text(sheetContext.t('Send teams')),
                    ),
                  ),
                ],
              ),
            ),
          );
        },
      ),
    );
    if (result == null || !mounted) return;
    final error = await app.assignTeams(incident, result);
    if (error != null && mounted) showMessage(context, error);
  }

  Future<void> _close(Incident incident) async {
    final outcome = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      builder: (sheetContext) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(sheetContext.t('Close incident: what happened?'),
                  style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
              const SizedBox(height: 8),
              for (final (o, icon) in _outcomes)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: IconBadge(icon, Palette.of(sheetContext).teal),
                  title: Text(sheetContext.t(o)),
                  onTap: () => Navigator.pop(sheetContext, o),
                ),
            ],
          ),
        ),
      ),
    );
    if (outcome == null || !mounted) return;
    final error = await context.appRead.closeIncident(incident, outcome);
    if (!mounted) return;
    if (error != null) {
      showMessage(context, error);
      return;
    }
    Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) {
    final app = context.app;
    final p = Palette.of(context);
    final incident = app.incidentById(widget.incidentId);
    if (incident == null) return const Scaffold();
    final officer = app.user?.role == Role.officer;
    final teams = app.teamsFor(incident);
    final km = distanceKm(app.station.lat, app.station.lng, incident.lat, incident.lng);
    final kmText = double.parse(km.toStringAsFixed(1));
    // Firefighters confirm each new briefing from the station with "I have read it".
    final firefighter = app.user?.role == Role.firefighter;
    final hasBriefing = incident.updates.any((u) => !u.mine);
    final acknowledged = incident.unreadBriefing == null;

    return Scaffold(
      appBar: AppBar(title: Text(context.t('Incident #{id}', {'id': incident.id}))),
      body: ListView(
          padding: pagePadding(context),
          children: [
            // ---- Header ----
            FadeIn(
              index: 0,
              child: HeroBanner(
                colors: incident.closed
                    ? [p.teal, const Color(0xFF0B3D39)]
                    : severityGradient(incident.severity),
                icon: incident.closed ? Icons.task_alt : Icons.local_fire_department,
                pulse: !incident.closed,
                top: Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Wrap(
                    spacing: 6,
                    runSpacing: 4,
                    children: [
                      if (incident.closed)
                        Pill(context.t('Closed: {outcome}', {'outcome': context.t(incident.outcome ?? '')}),
                            Colors.white),
                      Pill(context.t(incident.severity), Colors.white),
                      if (incident.spreading && !incident.closed)
                        Pill(context.t('Spreading'), Colors.white, icon: Icons.trending_up),
                    ],
                  ),
                ),
                title: context.t(incident.site),
                subtitle: '${context.t(incident.type)} · ${context.t(incident.zone)}',
                stats: [
                  HeroStat(context.t('{n} min', {'n': incident.minutesSince}), context.t('Since alert')),
                  HeroStat('${context.n(kmText)} km', context.t('Distance')),
                  HeroStat(context.t('{n} min', {'n': etaMinutes(km)}), context.t('Drive time')),
                ],
              ),
            ),
            const SizedBox(height: 12),

            // ---- Firefighter: confirm the briefing was read ----
            if (firefighter && hasBriefing && !incident.closed) ...[
              FadeIn(
                index: 1,
                child: acknowledged
                    ? Container(
                        padding: const EdgeInsets.all(14),
                        decoration: BoxDecoration(
                          color: p.teal.withValues(alpha: 0.12),
                          borderRadius: BorderRadius.circular(14),
                        ),
                        child: Row(
                          children: [
                            Icon(Icons.check_circle, color: p.teal, size: 28),
                            const SizedBox(width: 10),
                            Expanded(
                              child: Text(
                                context.t('You have read the latest briefing.'),
                                style: TextStyle(color: p.teal, fontWeight: FontWeight.w800, fontSize: 16),
                              ),
                            ),
                          ],
                        ),
                      )
                    : Card(
                        shape: RoundedRectangleBorder(
                          borderRadius: BorderRadius.circular(16),
                          side: BorderSide(color: p.fire, width: 2),
                        ),
                        child: Padding(
                          padding: const EdgeInsets.all(16),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              Row(
                                children: [
                                  Icon(Icons.campaign, color: p.fire, size: 30),
                                  const SizedBox(width: 10),
                                  Expanded(
                                    child: Text(
                                      context.t('New briefing from the station'),
                                      style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w900),
                                    ),
                                  ),
                                ],
                              ),
                              const SizedBox(height: 6),
                              Text(context.t('Read the hazards below, then tap the button so the station knows.'),
                                  style: TextStyle(color: p.muted)),
                              const SizedBox(height: 12),
                              SizedBox(
                                height: 58,
                                child: FilledButton.icon(
                                  onPressed: () => _acknowledge(incident),
                                  icon: const Icon(Icons.check_circle, size: 26),
                                  label: Text(context.t('I have read it'),
                                      style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w900)),
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
              ),
              const SizedBox(height: 12),
            ],

            TwoColumn(
              left: [
            // ---- Live camera: the site's real cameras, the one that saw the fire first ----
            if (incident.cameraFeeds.isNotEmpty)
              FadeIn(
                index: 1,
                child: Panel(
                  title: context.t('Live camera'),
                  icon: Icons.videocam_outlined,
                  child: LiveCameraPanel(feeds: incident.cameraFeeds),
                ),
              )
            // ---- No live camera: what the camera saw when the alert was raised ----
            else if (incident.fromCamera)
              FadeIn(
                index: 1,
                child: Panel(
                  title: context.t('Live snapshot'),
                  icon: Icons.videocam_outlined,
                  child: FireCam(camera: incident.camera, confidence: incident.confidence),
                ),
              ),
            FadeIn(
              index: 1,
              child: Panel(
                title: context.t('Route'),
                icon: Icons.route,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Row(
                      children: [
                        IconBadge(Icons.fire_truck, p.navy, size: 44),
                        Expanded(
                          child: Padding(
                            padding: const EdgeInsets.symmetric(horizontal: 8),
                            child: Column(
                              children: [
                                Text('${context.n(kmText)} km',
                                    style: TextStyle(color: p.navy, fontWeight: FontWeight.w800)),
                                const SizedBox(height: 4),
                                Row(
                                  children: [
                                    for (var d = 0; d < 14; d++)
                                      Expanded(
                                        child: Container(
                                          height: 3,
                                          margin: const EdgeInsets.symmetric(horizontal: 2),
                                          color: d.isEven ? p.navy : Colors.transparent,
                                        ),
                                      ),
                                    Icon(Icons.arrow_forward_ios, size: 12, color: p.navy),
                                  ],
                                ),
                              ],
                            ),
                          ),
                        ),
                        IconBadge(Icons.location_on, p.fire, size: 44),
                      ],
                    ),
                    const SizedBox(height: 6),
                    Row(
                      children: [
                        Expanded(
                          child: Text(context.t(app.station.name), style: TextStyle(color: p.muted, fontSize: 12)),
                        ),
                        Expanded(
                          child: Text(context.t(incident.site),
                              textAlign: TextAlign.right, style: TextStyle(color: p.muted, fontSize: 12)),
                        ),
                      ],
                    ),
                    if (incident.exits.isNotEmpty) ...[
                      const SizedBox(height: 12),
                      Container(
                        padding: const EdgeInsets.all(10),
                        decoration: BoxDecoration(
                          color: p.teal.withValues(alpha: 0.1),
                          borderRadius: BorderRadius.circular(10),
                        ),
                        child: Row(
                          children: [
                            Icon(Icons.door_front_door_outlined, size: 20, color: p.teal),
                            const SizedBox(width: 8),
                            Expanded(child: Text(context.t('Way in: {exits}', {'exits': context.t(incident.exits)}))),
                          ],
                        ),
                      ),
                    ],
                    const SizedBox(height: 8),
                    Text(context.t('Reported by: {source}', {'source': context.t(incident.source)}),
                        style: TextStyle(color: p.muted, fontSize: 12)),
                    if (!incident.closed) ...[
                      const SizedBox(height: 12),
                      SizedBox(
                        height: 52,
                        child: FilledButton.icon(
                          style: FilledButton.styleFrom(backgroundColor: p.navy),
                          onPressed: () => _navigate(incident),
                          icon: const Icon(Icons.navigation),
                          label: Text(context.t('Navigate in Google Maps')),
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ),
            FadeIn(
              index: 3,
              child: Panel(
                title: context.t('Teams'),
                icon: Icons.groups_outlined,
                trailing: officer && !incident.closed
                    ? FilledButton.tonalIcon(
                        onPressed: () => _assign(incident),
                        icon: const Icon(Icons.add, size: 18),
                        label: Text(context.t('Assign')),
                      )
                    : null,
                child: teams.isEmpty
                    ? Container(
                        padding: const EdgeInsets.all(10),
                        decoration: BoxDecoration(
                          color: p.amber.withValues(alpha: 0.12),
                          borderRadius: BorderRadius.circular(10),
                        ),
                        child: Row(
                          children: [
                            Icon(Icons.warning_amber_rounded, color: p.amber),
                            const SizedBox(width: 8),
                            Text(context.t('No team assigned yet'),
                                style: TextStyle(color: p.amber, fontWeight: FontWeight.w700)),
                          ],
                        ),
                      )
                    : Column(
                        children: [
                          for (final t in teams)
                            ListTile(
                              contentPadding: EdgeInsets.zero,
                              leading: CircleAvatar(
                                backgroundColor: p.teal,
                                child: Text(t.name.substring(t.name.length - 1),
                                    style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w800)),
                              ),
                              title: Text(context.t(t.name), style: const TextStyle(fontWeight: FontWeight.w700)),
                              subtitle: Text(context.t('{n} firefighters', {'n': t.members})),
                              trailing: Pill(context.t('On the way'), p.teal, icon: Icons.fire_truck_outlined),
                            ),
                        ],
                      ),
              ),
            ),
              ],
              right: [
            // ---- Floor plan ----
            FadeIn(
              index: 2,
              child: Panel(
                title: context.t('Floor plan'),
                icon: Icons.map_outlined,
                // The owner's uploaded plan when there is one, else a simple plan from the zone list.
                child: incident.floorPlanUrl.isNotEmpty
                    ? UploadedFloorPlan(url: incident.floorPlanUrl)
                    : FloorPlan(
                        fireZone: incident.zone,
                        zones: [incident.zone, ...incident.hazards.map((h) => h.zone)],
                        hazardZones: {for (final h in incident.hazards) h.zone},
                        exits: incident.exits,
                      ),
              ),
            ),
            FadeIn(
              index: 2,
              child: Panel(
                title: context.t('Briefing: hazards inside'),
                icon: Icons.warning_amber_rounded,
                trailing: Pill(context.n(incident.hazards.length), p.fire),
                child: incident.hazards.isEmpty
                    ? Text(context.t('No hazardous materials recorded.'), style: TextStyle(color: p.muted))
                    : Column(
                        children: [
                          for (final h in incident.hazards)
                            HazardTile(
                              material: h.material,
                              quantity: h.quantity,
                              zone: h.zone,
                              hazardClass: h.hazardClass,
                            ),
                        ],
                      ),
              ),
            ),
            FadeIn(
              index: 4,
              child: Panel(
                title: context.t('Updates'),
                icon: Icons.forum_outlined,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    if (!incident.closed) ...[
                      Row(
                        children: [
                          Expanded(
                            child: TextField(
                              controller: _update,
                              onSubmitted: (_) => _send(incident),
                              decoration: InputDecoration(
                                hintText: context.t('Write an update for the station'),
                                isDense: true,
                              ),
                            ),
                          ),
                          const SizedBox(width: 8),
                          IconButton.filled(
                            onPressed: () => _send(incident),
                            icon: const Icon(Icons.send),
                            tooltip: context.t('Send'),
                          ),
                        ],
                      ),
                      const SizedBox(height: 16),
                    ],
                    if (incident.updates.isEmpty)
                      Text(context.t('No updates yet.'), style: TextStyle(color: p.muted)),
                    for (var i = 0; i < incident.updates.length; i++)
                      TimelineEntry(
                        time: context.n(incident.updates[i].time),
                        title: context.t(incident.updates[i].author),
                        text: incident.updates[i].text,
                        color: i == 0 ? p.fire : p.navy,
                        last: i == incident.updates.length - 1,
                      ),
                  ],
                ),
              ),
            ),
              ],
            ),

            if (officer && !incident.closed) ...[
              const SizedBox(height: 16),
              SizedBox(
                height: 50,
                child: OutlinedButton.icon(
                  onPressed: () => _close(incident),
                  icon: const Icon(Icons.task_alt),
                  label: Text(context.t('Close incident')),
                ),
              ),
            ],
            const SizedBox(height: 24),
          ],
      ),
    );
  }
}
