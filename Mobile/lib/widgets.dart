// Building blocks shared by every screen: banners, charts, animated camera view,
// countdown, timeline, top-bar buttons and the tabbed screen frame.
import 'dart:async';
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import 'app_state.dart';
import 'data.dart';
import 'theme.dart';

// ======================================================================
// Colours and icons for values
// ======================================================================

Color severityColor(Palette p, String severity) => switch (severity) {
      'High' => p.fire,
      'Medium' => p.amber,
      _ => p.muted,
    };

List<Color> severityGradient(String severity) => switch (severity) {
      'High' => const [Color(0xFFE2541B), Color(0xFF8E1F06)],
      'Medium' => const [Color(0xFFD99A0B), Color(0xFF7A4E02)],
      _ => const [Color(0xFF55606E), Color(0xFF2A3038)],
    };

Color hazardColor(Palette p, String hazardClass) {
  if (hazardClass.startsWith('Flammable') || hazardClass == 'Water-reactive') return p.fire;
  if (hazardClass == 'Oxidizer') return p.amber;
  if (hazardClass == 'Corrosive' || hazardClass == 'Toxic') return p.navy;
  return p.muted;
}

IconData hazardIcon(String hazardClass) => switch (hazardClass) {
      'Flammable liquid' => Icons.water_drop,
      'Flammable gas' => Icons.propane_tank,
      'Flammable solid' => Icons.inventory_2,
      'Oxidizer' => Icons.bubble_chart,
      'Corrosive' => Icons.science,
      'Toxic' => Icons.dangerous,
      'Water-reactive' => Icons.water_damage,
      _ => Icons.category,
    };

// ======================================================================
// Animation helpers
// ======================================================================

/// Fades and slides a list item in. Later items arrive a little later.
class FadeIn extends StatelessWidget {
  const FadeIn({super.key, required this.index, required this.child});
  final int index;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0, end: 1),
      duration: Duration(milliseconds: 320 + 70 * index.clamp(0, 8)),
      curve: Curves.easeOutCubic,
      builder: (context, v, child) => Opacity(
        opacity: v,
        child: Transform.translate(offset: Offset(0, 18 * (1 - v)), child: child),
      ),
      child: child,
    );
  }
}

/// A ring that keeps growing and fading behind [child], like a siren.
class Pulse extends StatefulWidget {
  const Pulse({super.key, required this.child, this.color = Colors.white, this.size = 48});
  final Widget child;
  final Color color;
  final double size;

  @override
  State<Pulse> createState() => _PulseState();
}

class _PulseState extends State<Pulse> with SingleTickerProviderStateMixin {
  late final AnimationController _c =
      AnimationController(vsync: this, duration: const Duration(milliseconds: 1400))..repeat();

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: widget.size,
      height: widget.size,
      child: AnimatedBuilder(
        animation: _c,
        builder: (context, child) => Stack(
          alignment: Alignment.center,
          children: [
            Container(
              width: widget.size * (0.55 + 0.45 * _c.value),
              height: widget.size * (0.55 + 0.45 * _c.value),
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: widget.color.withValues(alpha: 0.35 * (1 - _c.value)),
              ),
            ),
            child!,
          ],
        ),
        child: widget.child,
      ),
    );
  }
}

/// Small blinking dot for "live".
class LiveDot extends StatelessWidget {
  const LiveDot({super.key, this.color = const Color(0xFFFF3B30), this.size = 8});
  final Color color;
  final double size;

  @override
  Widget build(BuildContext context) {
    return Pulse(
      color: color,
      size: size * 2.6,
      child: Container(
        width: size,
        height: size,
        decoration: BoxDecoration(color: color, shape: BoxShape.circle),
      ),
    );
  }
}

// ======================================================================
// Small pieces
// ======================================================================

/// Rounded coloured label, e.g. "High" or "Spreading".
class Pill extends StatelessWidget {
  const Pill(this.text, this.color, {super.key, this.icon, this.solid = false});
  final String text;
  final Color color;
  final IconData? icon;
  final bool solid; // white text on a solid colour

  @override
  Widget build(BuildContext context) {
    final fg = solid ? Colors.white : color;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 4),
      decoration: BoxDecoration(
        color: solid ? color : color.withValues(alpha: 0.14),
        borderRadius: BorderRadius.circular(999),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (icon != null) ...[Icon(icon, size: 13, color: fg), const SizedBox(width: 4)],
          Flexible(
            child: Text(
              text,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(color: fg, fontSize: 12, fontWeight: FontWeight.w700),
            ),
          ),
        ],
      ),
    );
  }
}

/// An icon in a tinted circle.
class IconBadge extends StatelessWidget {
  const IconBadge(this.icon, this.color, {super.key, this.size = 40});
  final IconData icon;
  final Color color;
  final double size;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(color: color.withValues(alpha: 0.14), shape: BoxShape.circle),
      child: Icon(icon, color: color, size: size * 0.52),
    );
  }
}

/// A card with an optional title row.
class Panel extends StatelessWidget {
  const Panel({super.key, this.title, this.icon, this.trailing, required this.child});
  final String? title;
  final IconData? icon;
  final Widget? trailing;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (title != null) ...[
              Row(
                children: [
                  if (icon != null) ...[Icon(icon, size: 20, color: p.fire), const SizedBox(width: 8)],
                  Expanded(
                    child: Text(title!, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
                  ),
                  ?trailing,
                ],
              ),
              const SizedBox(height: 12),
            ],
            child,
          ],
        ),
      ),
    );
  }
}

class SectionTitle extends StatelessWidget {
  const SectionTitle(this.text, {super.key});
  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(top: 22, bottom: 10),
      child: Text(
        text.toUpperCase(),
        style: TextStyle(
          fontSize: 12,
          fontWeight: FontWeight.w800,
          letterSpacing: 1.2,
          color: Palette.of(context).muted,
        ),
      ),
    );
  }
}

/// A soft box with an icon, a big value and a label.
class MetricBox extends StatelessWidget {
  const MetricBox({super.key, required this.icon, required this.value, required this.label, this.color});
  final IconData icon;
  final String value, label;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final c = color ?? p.ink;
    return Expanded(
      child: Container(
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(color: p.soft, borderRadius: BorderRadius.circular(14)),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(icon, size: 18, color: c),
            const SizedBox(height: 6),
            Text(value,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: c)),
            Text(label, style: TextStyle(fontSize: 11, color: p.muted)),
          ],
        ),
      ),
    );
  }
}

/// The orange flame square used as the logo.
class LogoMark extends StatelessWidget {
  const LogoMark({super.key, this.size = 36});
  final double size;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(size * 0.28),
        gradient: const LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [Color(0xFFFB923C), Color(0xFFC2410C)],
        ),
        boxShadow: [
          BoxShadow(color: const Color(0xFFC2410C).withValues(alpha: 0.45), blurRadius: size * 0.4),
        ],
      ),
      child: Icon(Icons.local_fire_department, color: Colors.white, size: size * 0.6),
    );
  }
}

/// Padding for a page's scroll view: on very wide screens the side padding grows
/// so the content stays centred, while the scrollbar stays at the window edge.
EdgeInsets pagePadding(BuildContext context) {
  final width = MediaQuery.sizeOf(context).width;
  final side = math.max(16.0, (width - 1280) / 2);
  return EdgeInsets.fromLTRB(side, 16, side, 16);
}

/// One column on a phone; 2 or 3 columns of cards on a wide screen.
class AdaptiveGrid extends StatelessWidget {
  const AdaptiveGrid({super.key, required this.children, this.minItemWidth = 400, this.spacing = 12});
  final List<Widget> children;
  final double minItemWidth, spacing;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, c) {
        final cols = math.max(1, ((c.maxWidth + spacing) / (minItemWidth + spacing)).floor());
        final w = (c.maxWidth - spacing * (cols - 1)) / cols;
        return Wrap(
          spacing: spacing,
          runSpacing: spacing,
          children: [for (final child in children) SizedBox(width: w, child: child)],
        );
      },
    );
  }
}

/// Two columns side by side on a wide screen, one after the other on a phone.
class TwoColumn extends StatelessWidget {
  const TwoColumn({super.key, required this.left, required this.right, this.spacing = 12});
  final List<Widget> left, right;
  final double spacing;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, c) {
        Widget col(List<Widget> items) => Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (var i = 0; i < items.length; i++) ...[
                  if (i > 0) SizedBox(height: spacing),
                  items[i],
                ],
              ],
            );
        if (c.maxWidth < 900) return col([...left, ...right]);
        return Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(child: col(left)),
            SizedBox(width: spacing),
            Expanded(child: col(right)),
          ],
        );
      },
    );
  }
}

class EmptyState extends StatelessWidget {
  const EmptyState({super.key, required this.icon, required this.title, required this.text});
  final IconData icon;
  final String title, text;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return Panel(
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 16),
        child: Column(
          children: [
            IconBadge(icon, p.teal, size: 56),
            const SizedBox(height: 10),
            Text(title, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
            const SizedBox(height: 4),
            Text(text, textAlign: TextAlign.center, style: TextStyle(color: p.muted)),
          ],
        ),
      ),
    );
  }
}

// ======================================================================
// Banner at the top of each tab
// ======================================================================

class HeroStat {
  const HeroStat(this.value, this.label);
  final String value, label;
}

class HeroBanner extends StatelessWidget {
  const HeroBanner({
    super.key,
    required this.colors,
    required this.icon,
    required this.title,
    required this.subtitle,
    this.stats = const [],
    this.pulse = false,
    this.top,
  });

  final List<Color> colors;
  final IconData icon;
  final String title, subtitle;
  final List<HeroStat> stats;
  final bool pulse;
  final Widget? top; // optional row above the title (pills)

  @override
  Widget build(BuildContext context) {
    final badge = Container(
      width: 44,
      height: 44,
      decoration: BoxDecoration(color: Colors.white.withValues(alpha: 0.18), shape: BoxShape.circle),
      child: Icon(icon, color: Colors.white, size: 24),
    );
    return Container(
      clipBehavior: Clip.antiAlias,
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(22),
        gradient: LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: colors),
        boxShadow: [BoxShadow(color: colors.first.withValues(alpha: 0.35), blurRadius: 18, offset: const Offset(0, 8))],
      ),
      child: Stack(
        children: [
          // Big faded icon in the corner, for texture.
          Positioned(
            right: -24,
            top: -18,
            child: Icon(icon, size: 150, color: Colors.white.withValues(alpha: 0.08)),
          ),
          Padding(
            padding: const EdgeInsets.all(20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    pulse ? Pulse(size: 56, child: badge) : badge,
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          ?top,
                          Text(title,
                              style: const TextStyle(
                                  color: Colors.white, fontSize: 21, fontWeight: FontWeight.w800, height: 1.2)),
                          const SizedBox(height: 2),
                          Text(subtitle, style: const TextStyle(color: Colors.white70, fontSize: 13)),
                        ],
                      ),
                    ),
                  ],
                ),
                if (stats.isNotEmpty) ...[
                  const SizedBox(height: 18),
                  Row(
                    children: [
                      for (var i = 0; i < stats.length; i++) ...[
                        if (i > 0) const SizedBox(width: 8),
                        Expanded(
                          child: Container(
                            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                            decoration: BoxDecoration(
                              color: Colors.white.withValues(alpha: 0.13),
                              borderRadius: BorderRadius.circular(14),
                              border: Border.all(color: Colors.white.withValues(alpha: 0.12)),
                            ),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(stats[i].value,
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: const TextStyle(
                                        color: Colors.white, fontSize: 20, fontWeight: FontWeight.w800)),
                                Text(stats[i].label,
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: const TextStyle(color: Colors.white70, fontSize: 11)),
                              ],
                            ),
                          ),
                        ),
                      ],
                    ],
                  ),
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// Ring that fills to [value] (0 to 1) with text in the middle.
class RiskRing extends StatelessWidget {
  const RiskRing({super.key, required this.value, required this.color, required this.center, this.label, this.size = 72});
  final double value;
  final Color color;
  final String center;
  final String? label;
  final double size;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return SizedBox(
      width: size,
      height: size,
      child: TweenAnimationBuilder<double>(
        tween: Tween(begin: 0, end: value.clamp(0.0, 1.0)),
        duration: const Duration(milliseconds: 900),
        curve: Curves.easeOutCubic,
        builder: (context, v, _) => CustomPaint(
          painter: _RingPainter(v, color, p.soft, size * 0.12),
          child: Center(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(center, style: TextStyle(fontSize: size * 0.26, fontWeight: FontWeight.w800, color: color)),
                if (label != null)
                  Text(label!, style: TextStyle(fontSize: size * 0.13, color: p.muted, height: 1)),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _RingPainter extends CustomPainter {
  _RingPainter(this.value, this.color, this.track, this.stroke);
  final double value, stroke;
  final Color color, track;

  @override
  void paint(Canvas canvas, Size size) {
    final rect = Offset(stroke / 2, stroke / 2) & Size(size.width - stroke, size.height - stroke);
    final base = Paint()
      ..color = track
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke;
    canvas.drawArc(rect, 0, math.pi * 2, false, base);
    canvas.drawArc(
      rect,
      -math.pi / 2,
      math.pi * 2 * value,
      false,
      Paint()
        ..color = color
        ..style = PaintingStyle.stroke
        ..strokeWidth = stroke
        ..strokeCap = StrokeCap.round,
    );
  }

  @override
  bool shouldRepaint(_RingPainter old) => old.value != value || old.color != color;
}

/// Bar for a zone's risk score out of 12.
class ScoreBar extends StatelessWidget {
  const ScoreBar({super.key, required this.score, required this.color});
  final int score;
  final Color color;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return Row(
      children: [
        for (var i = 1; i <= 12; i++)
          Expanded(
            child: Container(
              height: 6,
              margin: const EdgeInsets.symmetric(horizontal: 1),
              decoration: BoxDecoration(
                color: i <= score ? color : p.soft,
                borderRadius: BorderRadius.circular(3),
              ),
            ),
          ),
      ],
    );
  }
}

// ======================================================================
// Lists
// ======================================================================

/// One hazardous material, with a coloured edge and icon.
class HazardTile extends StatelessWidget {
  const HazardTile({super.key, required this.material, required this.quantity, required this.zone, required this.hazardClass});
  final String material, quantity, zone, hazardClass;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final c = hazardColor(p, hazardClass);
    return Container(
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: c.withValues(alpha: 0.07),
        borderRadius: BorderRadius.circular(12),
        border: Border(left: BorderSide(color: c, width: 4)),
      ),
      child: Row(
        children: [
          IconBadge(hazardIcon(hazardClass), c, size: 38),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(context.t(material), style: const TextStyle(fontWeight: FontWeight.w700)),
                Text('${context.t(quantity)} · ${context.t(zone)}', style: TextStyle(color: p.muted, fontSize: 12)),
              ],
            ),
          ),
          const SizedBox(width: 8),
          ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 120),
            child: Pill(context.t(hazardClass), c),
          ),
        ],
      ),
    );
  }
}

/// The floor plan the owner uploaded, loaded from the website with the user's sign-in.
/// Pinch to zoom. A PDF plan cannot be shown here, so the user is sent to the website.
class UploadedFloorPlan extends StatelessWidget {
  const UploadedFloorPlan({super.key, required this.url});
  final String url;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final api = context.app.api;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        ClipRRect(
          borderRadius: BorderRadius.circular(10),
          child: Container(
            color: p.soft,
            height: 240,
            child: InteractiveViewer(
              maxScale: 5,
              child: Image.network(
                api.fileUrl(url),
                headers: api.authHeaders,
                fit: BoxFit.contain,
                loadingBuilder: (context, child, progress) =>
                    progress == null ? child : const Center(child: CircularProgressIndicator()),
                errorBuilder: (context, error, stack) => Center(
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Text(
                      context.t('This floor plan is a PDF or could not load. Open it on the website.'),
                      textAlign: TextAlign.center,
                      style: TextStyle(color: p.muted),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
        const SizedBox(height: 6),
        Text(context.t('Uploaded by the owner. Pinch to zoom.'), style: TextStyle(color: p.muted, fontSize: 11)),
      ],
    );
  }
}

/// Simple floor plan drawn from the site's zone list: the burning room in red,
/// rooms holding hazardous materials in amber, and the way in at the bottom.
class FloorPlan extends StatelessWidget {
  const FloorPlan({
    super.key,
    required this.fireZone,
    required this.zones,
    required this.hazardZones,
    required this.exits,
  });
  final String fireZone;
  final List<String> zones;
  final Set<String> hazardZones;
  final String exits;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final rooms = <String>[];
    for (final z in zones) {
      if (!rooms.contains(z)) rooms.add(z);
    }
    Widget room(String name) {
      final fire = name == fireZone;
      final hazard = hazardZones.contains(name);
      final color = fire ? p.fire : (hazard ? p.amber : p.muted);
      return Container(
        padding: const EdgeInsets.all(8),
        decoration: BoxDecoration(
          color: fire ? p.fire.withValues(alpha: 0.18) : (hazard ? p.amber.withValues(alpha: 0.12) : p.soft),
          border: Border.all(color: color.withValues(alpha: fire ? 0.9 : 0.4), width: fire ? 2 : 1),
          borderRadius: BorderRadius.circular(6),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(fire ? Icons.local_fire_department : (hazard ? Icons.warning_amber_rounded : Icons.crop_square),
                size: 18, color: color),
            const SizedBox(height: 4),
            Text(context.t(name),
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: fire ? p.fire : p.ink, height: 1.15)),
          ],
        ),
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Container(
          padding: const EdgeInsets.all(8),
          decoration: BoxDecoration(
            border: Border.all(color: p.ink, width: 2.5),
            borderRadius: BorderRadius.circular(8),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              GridView.count(
                crossAxisCount: 2,
                shrinkWrap: true,
                physics: const NeverScrollableScrollPhysics(),
                mainAxisSpacing: 6,
                crossAxisSpacing: 6,
                childAspectRatio: 1.9,
                children: [for (final r in rooms) room(r)],
              ),
              const SizedBox(height: 6),
              // Corridor with the entrance.
              Container(
                padding: const EdgeInsets.symmetric(vertical: 8),
                decoration: BoxDecoration(
                  color: p.teal.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(6),
                ),
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Icon(Icons.door_front_door, size: 18, color: p.teal),
                    const SizedBox(width: 6),
                    Text(context.t('Way in'), style: TextStyle(color: p.teal, fontWeight: FontWeight.w800)),
                  ],
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 8),
        Wrap(
          spacing: 12,
          runSpacing: 4,
          children: [
            _legend(Icons.local_fire_department, p.fire, context.t('Fire here')),
            _legend(Icons.warning_amber_rounded, p.amber, context.t('Hazardous materials')),
            _legend(Icons.door_front_door, p.teal, context.t(exits)),
          ],
        ),
        const SizedBox(height: 4),
        Text(context.t('No floor plan uploaded yet, so this one is drawn from the owner\'s zone list.'),
            style: TextStyle(color: p.muted, fontSize: 11)),
      ],
    );
  }

  Widget _legend(IconData icon, Color color, String text) => Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 14, color: color),
          const SizedBox(width: 4),
          Flexible(child: Text(text, style: const TextStyle(fontSize: 11))),
        ],
      );
}

/// One entry in a vertical timeline.
class TimelineEntry extends StatelessWidget {
  const TimelineEntry({
    super.key,
    required this.time,
    required this.title,
    required this.text,
    required this.color,
    this.last = false,
  });
  final String time, title, text;
  final Color color;
  final bool last;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SizedBox(
            width: 22,
            child: Column(
              children: [
                const SizedBox(height: 4),
                Container(
                  width: 12,
                  height: 12,
                  decoration: BoxDecoration(
                    color: color,
                    shape: BoxShape.circle,
                    border: Border.all(color: color.withValues(alpha: 0.3), width: 3),
                  ),
                ),
                if (!last) Expanded(child: Container(width: 2, color: p.line)),
              ],
            ),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Padding(
              padding: EdgeInsets.only(bottom: last ? 0 : 16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(title, style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 13)),
                      ),
                      Text(time, style: TextStyle(color: p.muted, fontSize: 12)),
                    ],
                  ),
                  const SizedBox(height: 2),
                  Text(context.t(text)),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

// ======================================================================
// Alert pieces
// ======================================================================

/// Circle that empties as the guard's time runs out.
class CountdownRing extends StatelessWidget {
  const CountdownRing({super.key, required this.seconds, this.total = 60, this.size = 64, this.onDark = false});
  final int seconds, total;
  final double size;
  final bool onDark;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final urgent = seconds <= 15;
    final fg = onDark ? Colors.white : (urgent ? p.fire : p.ink);
    return SizedBox(
      width: size,
      height: size,
      child: Stack(
        fit: StackFit.expand,
        children: [
          CircularProgressIndicator(
            value: total == 0 ? 0 : seconds / total,
            strokeWidth: size * 0.09,
            strokeCap: StrokeCap.round,
            backgroundColor: onDark ? Colors.white24 : p.soft,
            color: onDark ? (urgent ? const Color(0xFFFFD166) : Colors.white) : (urgent ? p.fire : p.amber),
          ),
          Center(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(context.n(seconds),
                    style: TextStyle(fontWeight: FontWeight.w900, fontSize: size * 0.3, color: fg, height: 1)),
                Text(context.t('sec'), style: TextStyle(fontSize: size * 0.14, color: fg.withValues(alpha: 0.8))),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// The real live picture from a camera that uploads them (the ESP32-CAM): the newest
/// JPEG is fetched about once a second, with the AI's latest verdict in a badge.
class LiveCamera extends StatefulWidget {
  const LiveCamera({super.key, required this.feed});
  final CameraFeed feed;

  @override
  State<LiveCamera> createState() => _LiveCameraState();
}

class _LiveCameraState extends State<LiveCamera> {
  Timer? _frameTimer, _aiTimer;
  int _tick = 0;
  Map<String, dynamic>? _ai;

  @override
  void initState() {
    super.initState();
    _frameTimer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted) setState(() => _tick++);
    });
    _readAi();
    _aiTimer = Timer.periodic(const Duration(seconds: 3), (_) => _readAi());
  }

  Future<void> _readAi() async {
    if (widget.feed.aiUrl.isEmpty) return;
    final status = await context.appRead.api.cameraAiStatus(widget.feed.aiUrl);
    if (mounted) setState(() => _ai = status);
  }

  @override
  void dispose() {
    _frameTimer?.cancel();
    _aiTimer?.cancel();
    super.dispose();
  }

  Widget _tag(Widget child, Color background) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        decoration: BoxDecoration(color: background, borderRadius: BorderRadius.circular(6)),
        child: DefaultTextStyle.merge(
          style: const TextStyle(color: Colors.white, fontSize: 11, fontWeight: FontWeight.w700),
          child: child,
        ),
      );

  Widget? _aiBadge(BuildContext context) {
    final ai = _ai;
    if (ai == null) return null;
    final state = ai['state'];
    double pct(Object? v) => v is num ? v * 100 : 0;
    return switch (state) {
      'fire' => _tag(Text(context.t('AI: fire {pct}%', {'pct': pct(ai['fire']).round()})), const Color(0xFFDC2626)),
      'smoke' => _tag(Text(context.t('AI: smoke {pct}%', {'pct': pct(ai['smoke']).round()})), const Color(0xFFD97706)),
      'clear' => _tag(Text(context.t('AI: no fire')), const Color(0xFF15803D)),
      'waiting' => _tag(Text(context.t('AI: checking')), Colors.black54),
      _ => null,
    };
  }

  @override
  Widget build(BuildContext context) {
    final api = context.app.api;
    final feed = widget.feed;
    final url = api.fileUrl(feed.frameUrl);
    final zone = feed.zone.isEmpty ? '' : ' · ${context.t(feed.zone)}';
    final badge = _aiBadge(context);
    return AspectRatio(
      aspectRatio: 4 / 3,
      child: ClipRRect(
        borderRadius: BorderRadius.circular(14),
        child: Stack(
          fit: StackFit.expand,
          children: [
            Container(color: const Color(0xFF0E0F12)),
            Image.network(
              '$url${url.contains('?') ? '&' : '?'}t=$_tick',
              fit: BoxFit.cover,
              gaplessPlayback: true, // keep the last picture on screen while the next one loads
              errorBuilder: (context, error, stack) => Center(
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const Icon(Icons.videocam_off_outlined, color: Colors.white54, size: 36),
                      const SizedBox(height: 6),
                      Text(context.t('Waiting for the camera…'),
                          textAlign: TextAlign.center,
                          style: const TextStyle(color: Colors.white70, fontSize: 12, fontWeight: FontWeight.w600)),
                      Text(context.t('It shows here as soon as the camera sends a picture.'),
                          textAlign: TextAlign.center, style: const TextStyle(color: Colors.white54, fontSize: 11)),
                    ],
                  ),
                ),
              ),
            ),
            Positioned(
              top: 8,
              left: 8,
              child: _tag(
                Row(mainAxisSize: MainAxisSize.min, children: [
                  const LiveDot(size: 6),
                  const SizedBox(width: 4),
                  Text('${context.t('LIVE')} · ${feed.identifier}$zone'),
                ]),
                Colors.black54,
              ),
            ),
            if (badge != null) Positioned(top: 8, right: 8, child: badge),
          ],
        ),
      ),
    );
  }
}

/// One or more live cameras, with a chip row to switch between them.
class LiveCameraPanel extends StatefulWidget {
  const LiveCameraPanel({super.key, required this.feeds});
  final List<CameraFeed> feeds;

  @override
  State<LiveCameraPanel> createState() => _LiveCameraPanelState();
}

class _LiveCameraPanelState extends State<LiveCameraPanel> {
  int _index = 0;

  @override
  Widget build(BuildContext context) {
    final feeds = widget.feeds;
    if (feeds.isEmpty) return const SizedBox.shrink();
    final index = _index < feeds.length ? _index : 0;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        LiveCamera(key: ValueKey(feeds[index].identifier), feed: feeds[index]),
        if (feeds.length > 1) ...[
          const SizedBox(height: 8),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [
              for (var i = 0; i < feeds.length; i++)
                ChoiceChip(
                  label: Text(feeds[i].zone.isEmpty ? feeds[i].identifier : context.t(feeds[i].zone)),
                  selected: i == index,
                  onSelected: (_) => setState(() => _index = i),
                ),
            ],
          ),
        ],
      ],
    );
  }
}

/// Opens the live cameras of one site in a bottom sheet.
Future<void> showLiveCameras(BuildContext context, String title, List<CameraFeed> feeds) =>
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (sheetContext) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(title, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
              const SizedBox(height: 12),
              LiveCameraPanel(feeds: feeds),
            ],
          ),
        ),
      ),
    );

/// Animated stand-in for the live camera: flickering fire with the AI's
/// detection box drawn on it. If the alert has no camera name (should not happen,
/// every alert comes from an AI camera) it shows a plain "no camera" placeholder.
class FireCam extends StatefulWidget {
  const FireCam({super.key, this.camera, this.nearestCamera, this.confidence});
  final String? camera, nearestCamera;
  final double? confidence;

  @override
  State<FireCam> createState() => _FireCamState();
}

class _FireCamState extends State<FireCam> with SingleTickerProviderStateMixin {
  late final AnimationController _c =
      AnimationController(vsync: this, duration: const Duration(seconds: 3))..repeat();

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  Widget _tag(Widget child, Color background) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        decoration: BoxDecoration(color: background, borderRadius: BorderRadius.circular(6)),
        child: DefaultTextStyle.merge(
          style: const TextStyle(color: Colors.white, fontSize: 11, fontWeight: FontWeight.w700),
          child: child,
        ),
      );

  @override
  Widget build(BuildContext context) {
    final hasCamera = widget.camera != null;
    final label = widget.confidence == null
        ? ''
        : context.t('FIRE {pct}%', {'pct': (widget.confidence! * 100).round()});
    return AspectRatio(
      aspectRatio: 16 / 10,
      child: ClipRRect(
        borderRadius: BorderRadius.circular(14),
        child: Stack(
          fit: StackFit.expand,
          children: [
            AnimatedBuilder(
              animation: _c,
              builder: (context, _) => CustomPaint(
                painter: _FirePainter(_c.value, hasCamera, label),
              ),
            ),
            // "LIVE · camera name" in the top-left corner.
            if (hasCamera)
              Positioned(
                top: 8,
                left: 8,
                child: _tag(
                  Row(mainAxisSize: MainAxisSize.min, children: [
                    const LiveDot(size: 6),
                    const SizedBox(width: 4),
                    Text('${context.t('LIVE')} · ${widget.camera!}'),
                  ]),
                  Colors.black54,
                ),
              ),
            // No camera: a crossed-out camera icon in the middle, and the nearest camera if known.
            if (!hasCamera)
              Center(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const Icon(Icons.videocam_off_outlined, color: Colors.white54, size: 40),
                    const SizedBox(height: 6),
                    Text(context.t('No camera here'),
                        style: const TextStyle(color: Colors.white70, fontSize: 12, fontWeight: FontWeight.w600)),
                    if (widget.nearestCamera != null)
                      Text(context.t('Nearest camera: {camera}', {'camera': widget.nearestCamera!}),
                          style: const TextStyle(color: Colors.white54, fontSize: 11)),
                  ],
                ),
              ),
          ],
        ),
      ),
    );
  }
}

class _FirePainter extends CustomPainter {
  _FirePainter(this.t, this.camera, this.label);
  final double t; // 0..1, loops
  final bool camera; // false = no camera: only the empty dark room is drawn
  final String label;

  @override
  void paint(Canvas canvas, Size size) {
    final rect = Offset.zero & size;
    final base = size.shortestSide;
    final wave = t * math.pi * 2;

    // Room: dark background with floor lines for depth.
    canvas.drawRect(
      rect,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: camera
              ? const [Color(0xFF15110F), Color(0xFF2B1610)]
              : const [Color(0xFF1A1C21), Color(0xFF26282F)], // no camera: plain dark grey
        ).createShader(rect),
    );
    final line = Paint()
      ..color = Colors.white.withValues(alpha: 0.05)
      ..strokeWidth = 1;
    final vanish = Offset(size.width * 0.5, size.height * 0.42);
    for (var i = 0; i <= 10; i++) {
      canvas.drawLine(vanish, Offset(size.width * i / 10, size.height), line);
    }
    for (var i = 1; i < 6; i++) {
      final y = size.height * (0.5 + i * i * 0.018);
      canvas.drawLine(Offset(0, y), Offset(size.width, y), line);
    }

    final center = Offset(size.width * 0.56, size.height * 0.62);

    if (camera) {
      // Glow on the walls.
      canvas.drawCircle(
        center,
        base * 0.9,
        Paint()
          ..shader = RadialGradient(colors: [
            const Color(0xFFFF6A1A).withValues(alpha: 0.35 + 0.05 * math.sin(wave * 3)),
            const Color(0x00FF6A1A),
          ]).createShader(Rect.fromCircle(center: center, radius: base * 0.9)),
      );
      // Flames: a few soft blobs that wobble at different speeds.
      for (var k = 0; k < 6; k++) {
        final phase = k * 1.1;
        final wob = math.sin(wave * (2 + k) + phase);
        final r = base * (0.13 + 0.035 * k) * (1 + 0.1 * wob);
        final c = center + Offset(base * 0.05 * math.sin(wave + phase), -base * 0.05 * k + base * 0.015 * wob);
        canvas.drawCircle(
          c,
          r,
          Paint()
            ..blendMode = BlendMode.plus
            ..shader = RadialGradient(
              colors: [
                const Color(0xFFFFF1B8).withValues(alpha: (0.85 - k * 0.12).clamp(0.1, 1.0)),
                const Color(0xFFFF8A1F).withValues(alpha: (0.55 - k * 0.07).clamp(0.05, 1.0)),
                const Color(0x00FF3D00),
              ],
              stops: const [0, 0.45, 1],
            ).createShader(Rect.fromCircle(center: c, radius: r)),
        );
      }
      // Rising sparks.
      for (var s = 0; s < 7; s++) {
        final prog = (t * 2 + s / 7) % 1.0;
        final x = center.dx + base * 0.18 * math.sin(s * 2.3 + prog * 4);
        final y = center.dy - base * 0.55 * prog;
        canvas.drawCircle(
          Offset(x, y),
          1.6 * (1 - prog) + 0.4,
          Paint()..color = const Color(0xFFFFC266).withValues(alpha: 1 - prog),
        );
      }

      // AI detection box with corner brackets and its label.
      final box = Rect.fromCenter(center: center.translate(0, -base * 0.1), width: base * 0.6, height: base * 0.64);
      const amber = Color(0xFFFFB020);
      canvas.drawRect(
        box,
        Paint()
          ..color = amber.withValues(alpha: 0.4)
          ..style = PaintingStyle.stroke
          ..strokeWidth = 1,
      );
      final bracket = Paint()
        ..color = amber
        ..style = PaintingStyle.stroke
        ..strokeWidth = 3
        ..strokeCap = StrokeCap.round;
      final l = box.width * 0.2;
      void corner(Offset o, double dx, double dy) {
        canvas.drawLine(o, o + Offset(dx * l, 0), bracket);
        canvas.drawLine(o, o + Offset(0, dy * l), bracket);
      }

      corner(box.topLeft, 1, 1);
      corner(box.topRight, -1, 1);
      corner(box.bottomLeft, 1, -1);
      corner(box.bottomRight, -1, -1);
      if (label.isNotEmpty) {
        final tp = TextPainter(
          text: TextSpan(
            text: label,
            style: const TextStyle(color: Colors.black, fontSize: 11, fontWeight: FontWeight.w900, letterSpacing: 0.5),
          ),
          textDirection: TextDirection.ltr,
        )..layout();
        final tag = Rect.fromLTWH(box.left, box.top - tp.height - 6, tp.width + 10, tp.height + 4);
        canvas.drawRRect(RRect.fromRectAndRadius(tag, const Radius.circular(3)), Paint()..color = amber);
        tp.paint(canvas, Offset(tag.left + 5, tag.top + 2));
      }
    }

    // Scan line moving down the picture.
    final y = size.height * ((t * 2) % 1.0);
    final band = Rect.fromLTWH(0, y - 20, size.width, 20);
    canvas.drawRect(
      band,
      Paint()
        ..shader = LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [Colors.white.withValues(alpha: 0), Colors.white.withValues(alpha: 0.07)],
        ).createShader(band),
    );

    // Dark edges.
    canvas.drawRect(
      rect,
      Paint()
        ..shader = RadialGradient(
          radius: 0.9,
          colors: [Colors.transparent, Colors.black.withValues(alpha: 0.6)],
          stops: const [0.55, 1],
        ).createShader(rect),
    );
  }

  @override
  bool shouldRepaint(_FirePainter old) => old.t != t || old.label != label;
}

// ======================================================================
// Top-bar buttons
// ======================================================================

class LanguageButton extends StatelessWidget {
  const LanguageButton({super.key, this.onDark = false});
  final bool onDark;

  @override
  Widget build(BuildContext context) {
    final app = context.app;
    return TextButton(
      onPressed: () => context.appRead.toggleLanguage(),
      style: TextButton.styleFrom(
        foregroundColor: onDark ? Colors.white : Palette.of(context).fire,
        textStyle: const TextStyle(fontWeight: FontWeight.w800),
      ),
      child: Text(app.bangla ? 'EN' : 'বাংলা'),
    );
  }
}

class ThemeButton extends StatelessWidget {
  const ThemeButton({super.key, this.onDark = false});
  final bool onDark;

  @override
  Widget build(BuildContext context) {
    final dark = context.app.themeMode == ThemeMode.dark;
    return IconButton(
      tooltip: context.t(dark ? 'Light mode' : 'Dark mode'),
      color: onDark ? Colors.white : null,
      icon: Icon(dark ? Icons.light_mode_outlined : Icons.dark_mode_outlined),
      onPressed: () => context.appRead.toggleTheme(),
    );
  }
}

class AccountMenu extends StatelessWidget {
  const AccountMenu({super.key});

  @override
  Widget build(BuildContext context) {
    return PopupMenuButton<String>(
      icon: const Icon(Icons.account_circle_outlined, color: Colors.white),
      onSelected: (value) async {
        final app = context.appRead;
        if (value == 'refresh') {
          await app.refresh();
          if (!context.mounted) return;
          showMessage(context, app.connectionError ?? 'Up to date.');
        } else if (value == 'logout') {
          await app.logout();
        }
      },
      itemBuilder: (menuContext) => [
        PopupMenuItem(
          enabled: false,
          child: Text(menuContext.t('Signed in as {name}', {'name': menuContext.app.user?.username ?? ''})),
        ),
        PopupMenuItem(
          value: 'refresh',
          child: Row(children: [
            const Icon(Icons.refresh, size: 20),
            const SizedBox(width: 10),
            Text(menuContext.t('Refresh now')),
          ]),
        ),
        PopupMenuItem(
          value: 'logout',
          child: Row(children: [
            const Icon(Icons.logout, size: 20),
            const SizedBox(width: 10),
            Text(menuContext.t('Sign out')),
          ]),
        ),
      ],
    );
  }
}

// ======================================================================
// Screen frame with bottom tabs
// ======================================================================

class ShellTab {
  const ShellTab(this.label, this.icon, this.body, {this.badge = 0});
  final String label; // English, translated when shown
  final IconData icon;
  final Widget body;
  final int badge;
}

class RoleShell extends StatefulWidget {
  const RoleShell({super.key, required this.title, required this.subtitle, required this.tabs, this.accent});
  final String title, subtitle;
  final List<ShellTab> tabs;
  final Color? accent; // coloured line under the top bar, one colour per role

  @override
  State<RoleShell> createState() => _RoleShellState();
}

class _RoleShellState extends State<RoleShell> {
  int _index = 0;

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    final accent = widget.accent ?? p.fire;
    return Scaffold(
      appBar: AppBar(
        titleSpacing: 16,
        toolbarHeight: 64,
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(3),
          child: Container(
            height: 3,
            decoration: BoxDecoration(
              gradient: LinearGradient(colors: [accent, accent.withValues(alpha: 0)]),
            ),
          ),
        ),
        title: Row(
          children: [
            const LogoMark(size: 34),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(widget.title, style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w800)),
                  Text(
                    widget.subtitle,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontSize: 12, color: Colors.white70),
                  ),
                ],
              ),
            ),
          ],
        ),
        actions: const [LanguageButton(onDark: true), ThemeButton(onDark: true), AccountMenu(), SizedBox(width: 8)],
      ),
      body: IndexedStack(index: _index, children: [for (final t in widget.tabs) t.body]),
      bottomNavigationBar: widget.tabs.length < 2
          ? null
          : NavigationBar(
              selectedIndex: _index,
              onDestinationSelected: (i) => setState(() => _index = i),
              destinations: [
                for (final t in widget.tabs)
                  NavigationDestination(
                    icon: Badge(
                      isLabelVisible: t.badge > 0,
                      label: Text(context.n(t.badge)),
                      child: Icon(t.icon),
                    ),
                    label: context.t(t.label),
                  ),
              ],
            ),
    );
  }
}
