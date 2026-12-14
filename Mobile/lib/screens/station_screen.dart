// Fire station: station officer and firefighters see the same incidents.
// Only the officer can assign teams and close an incident.
import 'package:material_ui/material_ui.dart';

import '../app_state.dart';
import '../data.dart';
import '../theme.dart';
import '../widgets.dart';
import 'incident_screen.dart';

class StationHome extends StatelessWidget {
  const StationHome({super.key});

  @override
  Widget build(BuildContext context) {
    final app = context.app;
    final officer = app.user?.role == Role.officer;
    return RoleShell(
      title: context.t(officer ? 'Station officer' : 'Firefighter'),
      subtitle: '${context.t(station.name)} · ${context.t(station.code)}',
      accent: Palette.of(context).navy,
      tabs: [
        ShellTab('Incidents', Icons.local_fire_department_outlined, const _IncidentsTab(),
            badge: app.visibleIncidents.length),
        const ShellTab('Teams', Icons.groups_outlined, _TeamsTab()),
      ],
    );
  }
}

class _IncidentsTab extends StatelessWidget {
  const _IncidentsTab();

  @override
  Widget build(BuildContext context) {
    final app = context.app;
    final team = app.myTeam; // null for the station officer
    final active = app.visibleIncidents;
    final closed = team == null ? app.incidents.where((i) => i.closed).toList() : <Incident>[];
    final free = app.teams.where((t) => t.incidentId == null).toList();
    final waiting = active.where((i) => team != null && !i.acknowledgedBy.contains(team)).length;
    return ListView(
      padding: pagePadding(context),
      children: [
        FadeIn(
          index: 0,
          child: team != null
              ? HeroBanner(
                  colors: active.isEmpty
                      ? const [Color(0xFF2E5A88), Color(0xFF14233A)]
                      : const [Color(0xFFE2541B), Color(0xFF7A1A05)],
                  icon: Icons.fire_truck,
                  pulse: waiting > 0,
                  title: active.isEmpty
                      ? context.t('{team}: no assignment', {'team': context.t(team)})
                      : context.t('{team}: you are needed', {'team': context.t(team)}),
                  subtitle: active.isEmpty
                      ? context.t('Stay ready. Your assignment will appear here.')
                      : context.t('Open the briefing and tap “I have read it”.'),
                  stats: [
                    HeroStat(context.n(active.length), context.t('Assignments')),
                    HeroStat(context.n(waiting), context.t('Not read yet')),
                  ],
                )
              : HeroBanner(
            colors: const [Color(0xFF2E5A88), Color(0xFF14233A)],
            icon: Icons.fire_truck,
            pulse: active.isNotEmpty,
            title: context.t(station.name),
            subtitle: context.t('{code} · on duty', {'code': context.t(station.code)}),
            stats: [
              HeroStat(context.n(active.length), context.t('Active fires')),
              HeroStat(context.n(app.teams.length - free.length), context.t('Teams out')),
              HeroStat(context.n(free.fold<int>(0, (n, t) => n + t.members)), context.t('Ready')),
            ],
                ),
        ),
        const SizedBox(height: 16),
        if (active.isEmpty && team == null)
          EmptyState(
            icon: Icons.check_circle_outline,
            title: context.t('No active incidents'),
            text: context.t('New fires appear here as soon as they are confirmed.'),
          ),
        AdaptiveGrid(
          minItemWidth: 420,
          children: [
            for (var i = 0; i < active.length; i++) FadeIn(index: i + 1, child: _IncidentCard(incident: active[i])),
          ],
        ),
        if (closed.isNotEmpty) ...[
          SectionTitle(context.t('Closed today')),
          AdaptiveGrid(
            minItemWidth: 420,
            children: [for (final i in closed) _IncidentCard(incident: i)],
          ),
        ],
      ],
    );
  }
}

class _IncidentCard extends StatelessWidget {
  const _IncidentCard({required this.incident});
  final Incident incident;

  @override
  Widget build(BuildContext context) {
    final app = context.app;
    final p = Palette.of(context);
    final teams = app.teamsFor(incident);
    final km = distanceKm(station.lat, station.lng, incident.lat, incident.lng);
    final color = incident.closed ? p.teal : severityColor(p, incident.severity);
    return Card(
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: () => Navigator.of(context).push(
          MaterialPageRoute<void>(builder: (_) => IncidentScreen(incidentId: incident.id)),
        ),
        child: IntrinsicHeight(
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Container(width: 6, color: color),
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Wrap(
                                  spacing: 6,
                                  runSpacing: 4,
                                  children: [
                                    if (incident.closed)
                                      Pill(context.t('Closed'), p.teal, icon: Icons.task_alt)
                                    else
                                      Pill(context.t(incident.severity), color, solid: true),
                                    if (incident.spreading && !incident.closed)
                                      Pill(context.t('Spreading'), p.fire, icon: Icons.trending_up),
                                  ],
                                ),
                                const SizedBox(height: 8),
                                Text(context.t(incident.site),
                                    style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w800)),
                                Text('${context.t(incident.type)} · ${context.t(incident.zone)}',
                                    style: TextStyle(color: p.muted, fontSize: 13)),
                              ],
                            ),
                          ),
                          // Big "minutes since" number.
                          Container(
                            width: 58,
                            padding: const EdgeInsets.symmetric(vertical: 8),
                            decoration: BoxDecoration(
                              color: color.withValues(alpha: 0.1),
                              borderRadius: BorderRadius.circular(12),
                            ),
                            child: Column(
                              children: [
                                Text(context.n(incident.minutesSince),
                                    style: TextStyle(fontSize: 22, fontWeight: FontWeight.w900, color: color, height: 1)),
                                Text(context.t('min'), style: TextStyle(fontSize: 11, color: p.muted)),
                              ],
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 12),
                      Row(
                        children: [
                          Icon(Icons.near_me, size: 16, color: p.navy),
                          const SizedBox(width: 4),
                          Text(
                            context.t('{km} km · about {eta} min', {
                              'km': double.parse(km.toStringAsFixed(1)),
                              'eta': etaMinutes(km),
                            }),
                            style: TextStyle(color: p.navy, fontWeight: FontWeight.w700, fontSize: 13),
                          ),
                          const Spacer(),
                          for (final h in incident.hazards.take(4))
                            Padding(
                              padding: const EdgeInsets.only(left: 4),
                              child: Tooltip(
                                message: '${context.t(h.material)} (${context.t(h.hazardClass)})',
                                child: IconBadge(hazardIcon(h.hazardClass), hazardColor(p, h.hazardClass), size: 28),
                              ),
                            ),
                        ],
                      ),
                      if (!incident.closed && app.myTeam != null) ...[
                        const SizedBox(height: 10),
                        incident.acknowledgedBy.contains(app.myTeam)
                            ? Pill(context.t('Briefing read'), p.teal, icon: Icons.check_circle)
                            : Pill(context.t('New: open the briefing'), p.fire, icon: Icons.priority_high, solid: true),
                      ],
                      if (!incident.closed) ...[
                        const SizedBox(height: 10),
                        Container(
                          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
                          decoration: BoxDecoration(
                            color: (teams.isEmpty ? p.amber : p.teal).withValues(alpha: 0.1),
                            borderRadius: BorderRadius.circular(10),
                          ),
                          child: Row(
                            children: [
                              Icon(teams.isEmpty ? Icons.warning_amber_rounded : Icons.groups,
                                  size: 18, color: teams.isEmpty ? p.amber : p.teal),
                              const SizedBox(width: 8),
                              Expanded(
                                child: Text(
                                  teams.isEmpty
                                      ? context.t('No team assigned yet')
                                      : teams.map((t) => context.t(t.name)).join(', '),
                                  style: TextStyle(
                                    fontWeight: FontWeight.w700,
                                    color: teams.isEmpty ? p.amber : p.teal,
                                  ),
                                ),
                              ),
                              Icon(Icons.chevron_right, color: p.muted),
                            ],
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _TeamsTab extends StatelessWidget {
  const _TeamsTab();

  @override
  Widget build(BuildContext context) {
    final app = context.app;
    final p = Palette.of(context);
    final free = app.teams.where((t) => t.incidentId == null).length;
    return ListView(
      padding: pagePadding(context),
      children: [
        Row(
          children: [
            Pill(context.t('{n} free', {'n': free}), p.teal, icon: Icons.check_circle_outline),
            const SizedBox(width: 8),
            Pill(context.t('{n} out', {'n': app.teams.length - free}), p.fire, icon: Icons.fire_truck_outlined),
          ],
        ),
        const SizedBox(height: 12),
        GridView.extent(
          maxCrossAxisExtent: 240,
          shrinkWrap: true,
          physics: const NeverScrollableScrollPhysics(),
          mainAxisSpacing: 10,
          crossAxisSpacing: 10,
          childAspectRatio: 1.05,
          children: [
            for (var i = 0; i < app.teams.length; i++)
              FadeIn(index: i, child: _TeamCard(team: app.teams[i])),
          ],
        ),
      ],
    );
  }
}

class _TeamCard extends StatelessWidget {
  const _TeamCard({required this.team});
  final Team team;

  @override
  Widget build(BuildContext context) {
    final app = context.app;
    final p = Palette.of(context);
    final out = team.incidentId != null;
    final color = out ? p.fire : p.teal;
    final site = out ? app.incidentById(team.incidentId!)?.site : null;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Container(
                  width: 44,
                  height: 44,
                  alignment: Alignment.center,
                  decoration: BoxDecoration(
                    gradient: LinearGradient(colors: [color, color.withValues(alpha: 0.7)]),
                    borderRadius: BorderRadius.circular(12),
                  ),
                  child: Text(
                    team.name.substring(team.name.length - 1),
                    style: const TextStyle(color: Colors.white, fontSize: 20, fontWeight: FontWeight.w900),
                  ),
                ),
                const Spacer(),
                if (out) LiveDot(color: p.fire),
              ],
            ),
            const SizedBox(height: 10),
            Text(context.t(team.name), style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15)),
            const SizedBox(height: 4),
            Row(
              children: [
                for (var m = 0; m < team.members; m++) Icon(Icons.person, size: 16, color: p.muted),
              ],
            ),
            const Spacer(),
            Pill(out ? context.t(site ?? '') : context.t('Free, ready to go'), color,
                icon: out ? Icons.local_fire_department : Icons.check),
          ],
        ),
      ),
    );
  }
}
