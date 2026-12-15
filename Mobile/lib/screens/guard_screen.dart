// Security guard: alerts with the 60-second countdown, and a heat map of their sites.
import 'package:material_ui/material_ui.dart';

import '../app_state.dart';
import '../data.dart';
import '../theme.dart';
import '../widgets.dart';
import 'chat_screen.dart';

class GuardHome extends StatelessWidget {
  const GuardHome({super.key});

  @override
  Widget build(BuildContext context) {
    final app = context.app;
    return RoleShell(
      title: context.t('Security guard'),
      subtitle: context.t('{n} sites assigned to you', {'n': app.sites.length}),
      accent: Palette.of(context).amber,
      tabs: [
        ShellTab('Alerts', Icons.notifications_active_outlined, const _AlertsTab(),
            badge: app.guardAlerts.length),
        const ShellTab('My sites', Icons.grid_view_rounded, _HeatMapTab()),
        ShellTab('Messages', Icons.chat_bubble_outline, const ChatListTab(), badge: app.waitingChats),
      ],
    );
  }
}

class _AlertsTab extends StatelessWidget {
  const _AlertsTab();

  @override
  Widget build(BuildContext context) {
    final app = context.app;
    final p = Palette.of(context);
    final live = app.guardAlerts;
    final earlier = app.alerts.where((a) => a.status != AlertStatus.withGuard).toList();
    final sensors = app.sites.fold<int>(0, (n, s) => n + s.zones.where((z) => z.temp != null).length);
    final cameras = app.sites.fold<int>(0, (n, s) => n + s.zones.where((z) => z.critical).length);
    final stats = [
      HeroStat(context.n(app.sites.length), context.t('Sites')),
      HeroStat(context.n(sensors), context.t('Heat sensors')),
      HeroStat(context.n(cameras), context.t('Cameras')),
    ];
    return ListView(
      padding: pagePadding(context),
      children: [
        FadeIn(
          index: 0,
          child: live.isEmpty
              ? HeroBanner(
                  colors: [p.teal, const Color(0xFF0B3D39)],
                  icon: Icons.verified_user_outlined,
                  title: context.t('All quiet'),
                  subtitle: context.t('Nothing needs you right now.'),
                  stats: stats,
                )
              : HeroBanner(
                  colors: const [Color(0xFFE2541B), Color(0xFF7A1A05)],
                  icon: Icons.local_fire_department,
                  pulse: true,
                  title: context.t('{n} alerts need you', {'n': live.length}),
                  subtitle: context.t('Check each one before its timer runs out.'),
                  stats: stats,
                ),
        ),
        const SizedBox(height: 16),
        AdaptiveGrid(
          minItemWidth: 420,
          spacing: 16,
          children: [
            for (var i = 0; i < live.length; i++) FadeIn(index: i + 1, child: _GuardAlertCard(alert: live[i])),
          ],
        ),
        SectionTitle(context.t('Earlier')),
        AdaptiveGrid(
          minItemWidth: 380,
          spacing: 8,
          children: [
            for (var i = 0; i < earlier.length; i++) FadeIn(index: i + 2, child: AlertSummaryTile(alert: earlier[i])),
          ],
        ),
      ],
    );
  }
}

class _GuardAlertCard extends StatelessWidget {
  const _GuardAlertCard({required this.alert});
  final FireAlert alert;

  static const _reasons = [
    ('Cooking or normal heat', Icons.soup_kitchen_outlined),
    ('Sunlight or reflection', Icons.wb_sunny_outlined),
    ('Someone smoking', Icons.smoking_rooms_outlined),
    ('Other', Icons.more_horiz),
  ];

  Future<void> _cancel(BuildContext context) async {
    final reason = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      builder: (sheetContext) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(sheetContext.t('Why is it a false alarm?'),
                  style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
              const SizedBox(height: 8),
              for (final (r, icon) in _reasons)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: IconBadge(icon, Palette.of(sheetContext).teal),
                  title: Text(sheetContext.t(r)),
                  onTap: () => Navigator.pop(sheetContext, r),
                ),
            ],
          ),
        ),
      ),
    );
    if (reason == null || !context.mounted) return;
    final error = await context.appRead.cancelAlert(alert, reason);
    if (!context.mounted) return;
    showMessage(context, error ?? 'Alert cancelled. Thank you for checking.');
  }

  Future<void> _confirm(BuildContext context) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        icon: Icon(Icons.local_fire_department, color: Palette.of(dialogContext).fire, size: 40),
        title: Text(dialogContext.t('Report a real fire?')),
        content: Text(dialogContext.t('The owner and the fire station are told right away.')),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: Text(dialogContext.t('Go back')),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(dialogContext, true),
            child: Text(dialogContext.t('Yes, real fire')),
          ),
        ],
      ),
    );
    if (ok != true || !context.mounted) return;
    final error = await context.appRead.confirmFire(alert);
    if (!context.mounted) return;
    showMessage(context, error ?? 'Fire station alerted. Get people out and stay safe.');
  }

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final secs = alert.secondsLeft;
    const big = TextStyle(fontSize: 20, fontWeight: FontWeight.w900, letterSpacing: 0.5);
    return Card(
      clipBehavior: Clip.antiAlias,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(20),
        side: BorderSide(color: p.fire.withValues(alpha: 0.5), width: 1.5),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          // Header: which room, and how many seconds are left.
          Container(
            padding: const EdgeInsets.fromLTRB(16, 14, 14, 14),
            decoration: BoxDecoration(gradient: LinearGradient(colors: severityGradient(alert.severity))),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          const LiveDot(color: Colors.white, size: 7),
                          const SizedBox(width: 4),
                          Text(context.t('Fire alert!'),
                              style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w800)),
                        ],
                      ),
                      const SizedBox(height: 4),
                      Text(context.t(alert.zone),
                          style: const TextStyle(color: Colors.white, fontSize: 22, fontWeight: FontWeight.w900, height: 1.15)),
                      Text(context.t(alert.site), style: const TextStyle(color: Colors.white70, fontSize: 14)),
                    ],
                  ),
                ),
                const SizedBox(width: 8),
                CountdownRing(seconds: secs, onDark: true, size: 78),
              ],
            ),
          ),
          Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                FireCam(
                  camera: alert.camera,
                  nearestCamera: alert.nearestCamera,
                  temp: alert.temp,
                  confidence: alert.confidence,
                ),
                const SizedBox(height: 14),
                Row(
                  children: [
                    Icon(Icons.directions_run, color: p.amber, size: 26),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(context.t('Go and look, then press one button.'),
                          style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
                    ),
                  ],
                ),
                const SizedBox(height: 14),
                SizedBox(
                  height: 64,
                  child: FilledButton.icon(
                    onPressed: () => _confirm(context),
                    icon: const Icon(Icons.local_fire_department, size: 30),
                    label: Text(context.t('YES, FIRE'), style: big),
                  ),
                ),
                const SizedBox(height: 10),
                SizedBox(
                  height: 64,
                  child: FilledButton.icon(
                    style: FilledButton.styleFrom(backgroundColor: p.teal),
                    onPressed: () => _cancel(context),
                    icon: const Icon(Icons.check_circle, size: 30),
                    label: Text(context.t('NO FIRE'), style: big),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// One line per alert that is no longer waiting on the guard. Owners use it too.
class AlertSummaryTile extends StatelessWidget {
  const AlertSummaryTile({super.key, required this.alert});
  final FireAlert alert;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final (label, color, icon) = switch (alert.status) {
      AlertStatus.withControlRoom => (context.t('Control room checking'), p.navy, Icons.headset_mic_outlined),
      AlertStatus.withGuard => (
          context.t('With guard · {n}s left', {'n': alert.secondsLeft}),
          p.amber,
          Icons.timer_outlined
        ),
      AlertStatus.sentToStation => (context.t('Sent to fire station'), p.fire, Icons.fire_truck_outlined),
      AlertStatus.cancelled => (context.t('False alarm'), p.teal, Icons.check_circle_outline),
    };
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            IconBadge(icon, color, size: 42),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(context.t(alert.site), style: const TextStyle(fontWeight: FontWeight.w700)),
                  Text(context.t(alert.zone), style: TextStyle(color: p.muted, fontSize: 13)),
                  const SizedBox(height: 4),
                  // Temperature · time · note, wrapping onto a new line on narrow phones.
                  Text.rich(
                    TextSpan(
                      style: TextStyle(color: p.muted, fontSize: 12),
                      children: [
                        TextSpan(
                          text: '${context.n(alert.temp)} °C',
                          style: TextStyle(fontWeight: FontWeight.w700, color: tempColor(p, alert.temp)),
                        ),
                        TextSpan(text: ' · ${context.n(alert.detected)}'),
                        if (alert.note != null) TextSpan(text: ' · ${context.t(alert.note!)}'),
                      ],
                    ),
                  ),
                  const SizedBox(height: 8),
                  Pill(label, color),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Every zone of every site as a coloured tile: green is cool, red is hot.
class _HeatMapTab extends StatelessWidget {
  const _HeatMapTab();

  @override
  Widget build(BuildContext context) {
    final app = context.app;
    final p = Palette.of(context);
    return ListView(
      padding: pagePadding(context),
      children: [
        // Legend
        Row(
          children: [
            Text(context.t('Normal'), style: TextStyle(color: p.muted, fontSize: 12)),
            const SizedBox(width: 8),
            Expanded(
              child: Container(
                height: 8,
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(8),
                  gradient: LinearGradient(colors: [heatColor(25), heatColor(45), heatColor(80)]),
                ),
              ),
            ),
            const SizedBox(width: 8),
            Text(context.t('Hot'), style: TextStyle(color: p.muted, fontSize: 12)),
            const SizedBox(width: 12),
            Icon(Icons.videocam, size: 14, color: p.muted),
            const SizedBox(width: 4),
            Text(context.t('Camera'), style: TextStyle(color: p.muted, fontSize: 12)),
          ],
        ),
        const SizedBox(height: 12),
        AdaptiveGrid(
          minItemWidth: 520,
          spacing: 14,
          children: [
            for (var i = 0; i < app.sites.length; i++) FadeIn(index: i, child: _SiteHeat(site: app.sites[i])),
          ],
        ),
      ],
    );
  }
}

class _SiteHeat extends StatelessWidget {
  const _SiteHeat({required this.site});
  final Site site;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final hottest = site.zones.where((z) => z.temp != null).fold<Zone?>(
          null,
          (best, z) => best == null || z.temp! > best.temp! ? z : best,
        );
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                IconBadge(Icons.apartment, p.navy, size: 40),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(context.t(site.name), style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 15)),
                      Text(context.t('Guard post: {post}', {'post': context.t(site.guardPost)}),
                          style: TextStyle(color: p.muted, fontSize: 12)),
                    ],
                  ),
                ),
                if (hottest != null)
                  Pill(context.t('Max {t} °C', {'t': hottest.temp!}), tempColor(p, hottest.temp),
                      icon: Icons.thermostat),
              ],
            ),
            const SizedBox(height: 12),
            GridView.count(
              crossAxisCount: 3,
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              mainAxisSpacing: 6,
              crossAxisSpacing: 6,
              childAspectRatio: 1.35,
              children: [
                for (final z in site.zones)
                  Container(
                    padding: const EdgeInsets.all(8),
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(10),
                      gradient: LinearGradient(
                        begin: Alignment.topLeft,
                        end: Alignment.bottomRight,
                        colors: [heatColor(z.temp), heatColor(z.temp).withValues(alpha: 0.75)],
                      ),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Expanded(
                              child: Text(
                                z.temp == null ? '—' : '${context.n(z.temp!.round())}°',
                                style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w900, fontSize: 18),
                              ),
                            ),
                            if (z.critical) const Icon(Icons.videocam, size: 14, color: Colors.white),
                          ],
                        ),
                        const Spacer(),
                        Text(
                          context.t(z.name),
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(color: Colors.white, fontSize: 11, fontWeight: FontWeight.w600, height: 1.15),
                        ),
                      ],
                    ),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
