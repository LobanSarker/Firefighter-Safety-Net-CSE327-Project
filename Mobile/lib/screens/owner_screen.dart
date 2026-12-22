// Owner / manager: alerts at their sites, and each site's zones and hazards.
import 'package:material_ui/material_ui.dart';

import '../app_state.dart';
import '../data.dart';
import '../theme.dart';
import '../widgets.dart';
import 'chat_screen.dart';
import 'guard_screen.dart' show AlertSummaryTile;

class OwnerHome extends StatelessWidget {
  const OwnerHome({super.key});

  @override
  Widget build(BuildContext context) {
    final app = context.app;
    final open = app.alerts.where((a) => a.status != AlertStatus.cancelled).length;
    return RoleShell(
      title: context.t('Owner / manager'),
      subtitle: context.t('{n} sites', {'n': app.sites.length}),
      accent: Palette.of(context).teal,
      tabs: [
        ShellTab('Alerts', Icons.notifications_outlined, const _OwnerAlertsTab(), badge: open),
        const ShellTab('My sites', Icons.apartment_outlined, _SitesTab()),
        ShellTab('Messages', Icons.chat_bubble_outline, const ChatListTab(), badge: app.waitingChats),
      ],
    );
  }
}

class _OwnerAlertsTab extends StatelessWidget {
  const _OwnerAlertsTab();

  Future<void> _escalate(BuildContext context, FireAlert alert) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        icon: Icon(Icons.campaign_outlined, color: Palette.of(dialogContext).fire, size: 40),
        title: Text(dialogContext.t('Emergency escalate?')),
        content: Text(dialogContext.t('Skip the guard and send this to the fire station now.')),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: Text(dialogContext.t('Go back')),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(dialogContext, true),
            child: Text(dialogContext.t('Send to fire station')),
          ),
        ],
      ),
    );
    if (ok != true || !context.mounted) return;
    final error = await context.appRead.ownerEscalate(alert);
    if (!context.mounted) return;
    showMessage(context, error ?? 'Sent to the fire station.');
  }

  @override
  Widget build(BuildContext context) {
    final app = context.app;
    final p = Palette.of(context);
    final withGuard = app.guardAlerts;
    final others = app.alerts.where((a) => a.status != AlertStatus.withGuard).toList();
    final sent = app.alerts.where((a) => a.status == AlertStatus.sentToStation).length;
    final falseAlarms = app.alerts.where((a) => a.status == AlertStatus.cancelled).length;
    final calm = withGuard.isEmpty && sent == 0;

    return ListView(
      padding: pagePadding(context),
      children: [
        FadeIn(
          index: 0,
          child: HeroBanner(
            colors: calm
                ? [p.teal, const Color(0xFF0B3D39)]
                : withGuard.isNotEmpty
                    ? const [Color(0xFFD99A0B), Color(0xFF7A3E02)]
                    : const [Color(0xFFE2541B), Color(0xFF7A1A05)],
            icon: calm ? Icons.verified_user_outlined : Icons.notifications_active,
            pulse: !calm,
            title: calm
                ? context.t('All your sites are safe')
                : withGuard.isNotEmpty
                    ? context.t('Your guard is checking an alert')
                    : context.t('The fire station is responding'),
            subtitle: context.t('Live status of your {n} sites', {'n': app.sites.length}),
            stats: [
              HeroStat(context.n(withGuard.length), context.t('Being checked')),
              HeroStat(context.n(sent), context.t('Sent to station')),
              HeroStat(context.n(falseAlarms), context.t('False alarms')),
            ],
          ),
        ),
        if (withGuard.isNotEmpty) SectionTitle(context.t('Being checked by your guard')),
        AdaptiveGrid(
          minItemWidth: 420,
          children: [
          for (var i = 0; i < withGuard.length; i++)
          FadeIn(
            index: i + 1,
            child: Card(
              clipBehavior: Clip.antiAlias,
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Row(
                      children: [
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(context.t(withGuard[i].site),
                                  style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
                              Text(context.t(withGuard[i].zone), style: TextStyle(color: p.muted)),
                            ],
                          ),
                        ),
                        CountdownRing(seconds: withGuard[i].secondsLeft, size: 56),
                      ],
                    ),
                    const SizedBox(height: 10),
                    FireCam(
                      camera: withGuard[i].camera,
                      nearestCamera: withGuard[i].nearestCamera,
                      confidence: withGuard[i].confidence,
                    ),
                    const SizedBox(height: 10),
                    Text(
                      context.t('If the guard does not answer in time, the fire station is told automatically.'),
                      style: TextStyle(color: p.muted, fontSize: 13),
                    ),
                    const SizedBox(height: 10),
                    SizedBox(
                      height: 50,
                      child: FilledButton.icon(
                        onPressed: () => _escalate(context, withGuard[i]),
                        icon: const Icon(Icons.campaign_outlined),
                        label: Text(context.t('Emergency escalate')),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
          ],
        ),
        SectionTitle(context.t('Earlier')),
        AdaptiveGrid(
          minItemWidth: 380,
          spacing: 8,
          children: [
            for (var i = 0; i < others.length; i++) FadeIn(index: i + 2, child: AlertSummaryTile(alert: others[i])),
          ],
        ),
      ],
    );
  }
}

class _SitesTab extends StatelessWidget {
  const _SitesTab();

  @override
  Widget build(BuildContext context) {
    final app = context.app;
    final p = Palette.of(context);
    return ListView(
      padding: pagePadding(context),
      children: [
        AdaptiveGrid(
          minItemWidth: 380,
          children: [
            for (var i = 0; i < app.sites.length; i++) FadeIn(index: i, child: _SiteCard(site: app.sites[i])),
          ],
        ),
        const SizedBox(height: 12),
        Text(
          context.t('The ring shows how many zones are high risk. Every zone has an AI camera.'),
          textAlign: TextAlign.center,
          style: TextStyle(color: p.muted, fontSize: 12),
        ),
      ],
    );
  }
}

class _SiteCard extends StatelessWidget {
  const _SiteCard({required this.site});
  final Site site;

  @override
  Widget build(BuildContext context) {
    final app = context.app;
    final p = Palette.of(context);
    final critical = site.zones.where((z) => z.critical).length;
    final offline = site.zones.where((z) => z.offline).length;
    return Card(
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: () => Navigator.of(context).push(
          MaterialPageRoute<void>(builder: (_) => SiteScreen(siteId: site.id)),
        ),
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  RiskRing(
                    value: critical / site.zones.length,
                    color: p.fire,
                    center: '${context.n(critical)}/${context.n(site.zones.length)}',
                    label: context.t('high risk'),
                    size: 74,
                  ),
                  const SizedBox(width: 14),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Wrap(
                          spacing: 6,
                          runSpacing: 4,
                          children: [
                            siteStatus(context, app, site),
                            if (site.reviewOverdue)
                              Pill(context.t('Check hazard list'), p.amber, icon: Icons.history),
                          ],
                        ),
                        const SizedBox(height: 6),
                        Text(context.t(site.name), style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w800)),
                        Text('${context.t(site.type)} · ${context.t(site.address)}',
                            style: TextStyle(color: p.muted, fontSize: 13)),
                      ],
                    ),
                  ),
                  Icon(Icons.chevron_right, color: p.muted),
                ],
              ),
              // How many AI cameras watch the site, and how many have stopped reporting.
              const SizedBox(height: 12),
              Row(
                children: [
                  Pill(context.t('Cameras: {n}', {'n': site.cameraCount}), p.teal, icon: Icons.videocam_outlined),
                  if (offline > 0) ...[
                    const SizedBox(width: 6),
                    Pill(context.t('{n} offline', {'n': offline}), p.muted, icon: Icons.videocam_off_outlined),
                  ],
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// "Fire reported", "Alert with guard" or "All normal", from the site's alerts.
Widget siteStatus(BuildContext context, AppState app, Site s) {
  final p = Palette.of(context);
  final siteAlerts = app.alerts.where((a) => a.siteId == s.id);
  if (siteAlerts.any((a) => a.status == AlertStatus.sentToStation)) {
    return Pill(context.t('Fire reported'), p.fire, icon: Icons.local_fire_department);
  }
  if (siteAlerts.any((a) => a.status == AlertStatus.withGuard)) {
    return Pill(context.t('Alert with guard'), p.amber, icon: Icons.timer_outlined);
  }
  return Pill(context.t('All normal'), p.teal, icon: Icons.check_circle_outline);
}

class SiteScreen extends StatelessWidget {
  const SiteScreen({super.key, required this.siteId});
  final int siteId;

  @override
  Widget build(BuildContext context) {
    final app = context.app;
    final p = Palette.of(context);
    final s = app.siteById(siteId);
    if (s == null) return const Scaffold();
    final zones = [...s.zones]..sort((a, b) => b.total.compareTo(a.total));
    final critical = s.zones.where((z) => z.critical).length;

    return Scaffold(
      appBar: AppBar(title: Text(context.t(s.name))),
      body: ListView(
          padding: pagePadding(context),
          children: [
            FadeIn(
              index: 0,
              child: HeroBanner(
                colors: const [Color(0xFF26282F), Color(0xFF0E0F12)],
                icon: Icons.apartment,
                top: Padding(padding: const EdgeInsets.only(bottom: 6), child: siteStatus(context, app, s)),
                title: context.t(s.name),
                subtitle: '${context.t(s.type)} · ${context.t(s.address)}',
                stats: [
                  HeroStat(context.n(s.zones.length), context.t('Zones')),
                  HeroStat(context.n(critical), context.t('High-risk zones')),
                  HeroStat(context.n(s.hazards.length), context.t('Hazards')),
                ],
              ),
            ),
            const SizedBox(height: 12),
            TwoColumn(
              left: [
            if (s.cameras.isNotEmpty)
              FadeIn(
                index: 1,
                child: Panel(
                  title: context.t('Live camera'),
                  icon: Icons.videocam_outlined,
                  child: LiveCameraPanel(feeds: s.cameras),
                ),
              ),
            FadeIn(
              index: 1,
              child: Panel(
                title: context.t('Zones and risk scores'),
                icon: Icons.analytics_outlined,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      context.t('Each zone is scored 1 to 3 for ignition (I), fuel (F), people (P) and value (V). '
                          'High scores make a zone high risk. Every zone has an AI camera.'),
                      style: TextStyle(color: p.muted, fontSize: 13),
                    ),
                    const SizedBox(height: 8),
                    for (final z in zones)
                      Padding(
                        padding: const EdgeInsets.symmetric(vertical: 8),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            Row(
                              children: [
                                Icon(z.offline ? Icons.videocam_off_outlined : Icons.videocam_outlined,
                                    size: 18, color: z.critical ? p.fire : p.muted),
                                const SizedBox(width: 8),
                                Expanded(
                                  child: Text(context.t(z.name), style: const TextStyle(fontWeight: FontWeight.w700)),
                                ),
                                if (z.offline)
                                  Padding(
                                    padding: const EdgeInsets.only(right: 8),
                                    child: Pill(context.t('Offline'), p.muted),
                                  ),
                                Text('${context.n(z.total)}/${context.n(12)}',
                                    style: TextStyle(
                                        fontWeight: FontWeight.w900, color: z.critical ? p.fire : p.ink)),
                              ],
                            ),
                            const SizedBox(height: 6),
                            ScoreBar(score: z.total, color: z.critical ? p.fire : p.teal),
                            const SizedBox(height: 6),
                            Row(
                              children: [
                                for (final (k, v) in [
                                  ('I', z.ignition),
                                  ('F', z.fuel),
                                  ('P', z.people),
                                  ('V', z.value),
                                ])
                                  Padding(
                                    padding: const EdgeInsets.only(right: 6),
                                    child: Pill('$k ${context.n(v)}', v == 3 ? p.fire : p.muted),
                                  ),
                                const Spacer(),
                                Text(
                                  context.t(z.critical ? 'High risk' : 'Normal'),
                                  style: TextStyle(fontSize: 11, color: z.critical ? p.fire : p.muted),
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                  ],
                ),
              ),
            ),
              ],
              right: [
            FadeIn(
              index: 2,
              child: Panel(
                title: context.t('Hazardous materials'),
                icon: Icons.warning_amber_rounded,
                trailing: FilledButton.tonalIcon(
                  onPressed: () => showAddHazard(context, s),
                  icon: const Icon(Icons.add, size: 18),
                  label: Text(context.t('Add')),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    // 90-day review reminder (proposal user story 2).
                    Container(
                      margin: const EdgeInsets.only(bottom: 10),
                      padding: const EdgeInsets.all(10),
                      decoration: BoxDecoration(
                        color: (s.reviewOverdue ? p.amber : p.teal).withValues(alpha: 0.12),
                        borderRadius: BorderRadius.circular(10),
                      ),
                      child: Row(
                        children: [
                          Icon(s.reviewOverdue ? Icons.history : Icons.verified_outlined,
                              color: s.reviewOverdue ? p.amber : p.teal),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              s.reviewOverdue
                                  ? context.t('Not checked for {n} days. Please check this list.', {'n': s.reviewedDaysAgo})
                                  : context.t('Checked {n} days ago. Firefighters get this list with every alert.',
                                      {'n': s.reviewedDaysAgo}),
                              style: const TextStyle(fontSize: 13),
                            ),
                          ),
                          if (s.reviewOverdue)
                            TextButton(
                              onPressed: () async {
                                final error = await context.appRead.markReviewed(s);
                                if (error != null && context.mounted) showMessage(context, error);
                              },
                              child: Text(context.t('It is correct')),
                            ),
                        ],
                      ),
                    ),
                    for (final h in s.hazards)
                      HazardTile(material: h.material, quantity: h.quantity, zone: h.zone, hazardClass: h.hazardClass),
                  ],
                ),
              ),
            ),
              ],
            ),
            const SizedBox(height: 24),
          ],
      ),
    );
  }
}

/// Bottom sheet where the owner adds one hazardous material to a site.
Future<void> showAddHazard(BuildContext context, Site site) async {
  final material = TextEditingController();
  final quantity = TextEditingController();
  var hazardClass = hazardClasses.first;
  var zone = site.zones.first.name;
  String? error;

  final hazard = await showModalBottomSheet<Hazard>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (sheetContext) => StatefulBuilder(
      builder: (sheetContext, setSheet) => Padding(
        // Lift the sheet above the keyboard.
        padding: EdgeInsets.fromLTRB(16, 0, 16, 16 + MediaQuery.viewInsetsOf(sheetContext).bottom),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(sheetContext.t('Add hazardous material'),
                style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
            const SizedBox(height: 12),
            TextField(
              controller: material,
              decoration: InputDecoration(labelText: sheetContext.t('What is it? (e.g. Diesel)')),
            ),
            const SizedBox(height: 10),
            DropdownButtonFormField<String>(
              initialValue: hazardClass,
              isExpanded: true,
              decoration: InputDecoration(labelText: sheetContext.t('Type of danger')),
              items: [
                for (final c in hazardClasses)
                  DropdownMenuItem(
                    value: c,
                    child: Row(children: [
                      Icon(hazardIcon(c), size: 18, color: hazardColor(Palette.of(sheetContext), c)),
                      const SizedBox(width: 8),
                      Text(sheetContext.t(c)),
                    ]),
                  ),
              ],
              onChanged: (v) => setSheet(() => hazardClass = v ?? hazardClass),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: quantity,
              decoration: InputDecoration(labelText: sheetContext.t('How much? (e.g. 20 L, 3 cylinders)')),
            ),
            const SizedBox(height: 10),
            DropdownButtonFormField<String>(
              initialValue: zone,
              isExpanded: true,
              decoration: InputDecoration(labelText: sheetContext.t('Where is it kept?')),
              items: [
                for (final z in site.zones) DropdownMenuItem(value: z.name, child: Text(sheetContext.t(z.name))),
              ],
              onChanged: (v) => setSheet(() => zone = v ?? zone),
            ),
            if (error != null) ...[
              const SizedBox(height: 8),
              Text(error!, style: TextStyle(color: Palette.of(sheetContext).fire)),
            ],
            const SizedBox(height: 14),
            SizedBox(
              height: 50,
              child: FilledButton.icon(
                icon: const Icon(Icons.save_outlined),
                label: Text(sheetContext.t('Save')),
                onPressed: () {
                  if (material.text.trim().isEmpty || quantity.text.trim().isEmpty) {
                    setSheet(() => error = sheetContext.tRead('Fill in what it is and how much.'));
                    return;
                  }
                  Navigator.pop(
                    sheetContext,
                    Hazard(material.text.trim(), hazardClass, quantity.text.trim(), zone),
                  );
                },
              ),
            ),
          ],
        ),
      ),
    ),
  );
  if (hazard == null || !context.mounted) return;
  final saveError = await context.appRead.addHazard(site, hazard);
  if (!context.mounted) return;
  showMessage(context, saveError ?? 'Saved. Firefighters will see it with the next alert.');
}
