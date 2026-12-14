// Colours and theme. Same colours as the website (app.css), light and dark.
import 'package:material_ui/material_ui.dart';

class Palette {
  const Palette({
    required this.ink,
    required this.muted,
    required this.line,
    required this.page,
    required this.card,
    required this.soft,
    required this.side,
    required this.fire,
    required this.teal,
    required this.navy,
    required this.amber,
  });

  final Color ink; // main text
  final Color muted; // secondary text
  final Color line; // borders
  final Color page; // page background
  final Color card; // cards and panels
  final Color soft; // light grey fills
  final Color side; // top bar, dark in both modes
  final Color fire;
  final Color teal;
  final Color navy;
  final Color amber;

  static const light = Palette(
    ink: Color(0xFF16171B),
    muted: Color(0xFF55575E),
    line: Color(0xFFE2DDD3),
    page: Color(0xFFF6F3EC),
    card: Color(0xFFFFFFFF),
    soft: Color(0xFFEFECE6),
    side: Color(0xFF16171B),
    fire: Color(0xFFC2410C),
    teal: Color(0xFF0F6E66),
    navy: Color(0xFF2E5A88),
    amber: Color(0xFFB8860B),
  );

  static const dark = Palette(
    ink: Color(0xFFECEAE5),
    muted: Color(0xFFA0A2AA),
    line: Color(0xFF34363D),
    page: Color(0xFF111216),
    card: Color(0xFF1B1C21),
    soft: Color(0xFF282A30),
    side: Color(0xFF0B0C0F),
    fire: Color(0xFFEA6C34),
    teal: Color(0xFF46B2A6),
    navy: Color(0xFF78A4D6),
    amber: Color(0xFFF2B705),
  );

  static Palette of(BuildContext context) =>
      Theme.of(context).brightness == Brightness.dark ? dark : light;
}

ThemeData buildTheme(Brightness brightness) {
  final p = brightness == Brightness.dark ? Palette.dark : Palette.light;
  final radius = BorderRadius.circular(10);
  return ThemeData(
    useMaterial3: true,
    brightness: brightness,
    colorScheme: ColorScheme(
      brightness: brightness,
      primary: p.fire,
      onPrimary: Colors.white,
      secondary: p.teal,
      onSecondary: Colors.white,
      error: p.fire,
      onError: Colors.white,
      surface: p.card,
      onSurface: p.ink,
    ),
    scaffoldBackgroundColor: p.page,
    dividerColor: p.line,
    appBarTheme: AppBarTheme(
      backgroundColor: p.side,
      foregroundColor: Colors.white,
      elevation: 0,
      scrolledUnderElevation: 0,
    ),
    cardTheme: CardThemeData(
      color: p.card,
      elevation: 0,
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: BorderSide(color: p.line),
      ),
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: p.card,
      indicatorColor: p.fire.withValues(alpha: 0.15),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: p.card,
      border: OutlineInputBorder(borderRadius: radius, borderSide: BorderSide(color: p.line)),
      enabledBorder: OutlineInputBorder(borderRadius: radius, borderSide: BorderSide(color: p.line)),
      focusedBorder: OutlineInputBorder(borderRadius: radius, borderSide: BorderSide(color: p.fire, width: 2)),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: p.fire,
        foregroundColor: Colors.white,
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
        shape: RoundedRectangleBorder(borderRadius: radius),
        textStyle: const TextStyle(fontWeight: FontWeight.w600),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: p.ink,
        side: BorderSide(color: p.ink),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
        shape: RoundedRectangleBorder(borderRadius: radius),
        textStyle: const TextStyle(fontWeight: FontWeight.w600),
      ),
    ),
  );
}
