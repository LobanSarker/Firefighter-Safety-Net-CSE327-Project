import 'package:material_ui/material_ui.dart';

import '../app_state.dart';
import '../data.dart';
import '../theme.dart';
import '../widgets.dart';

IconData roleIcon(Role role) => switch (role) {
      Role.guard => Icons.shield_outlined,
      Role.officer => Icons.local_police_outlined,
      Role.firefighter => Icons.fire_truck_outlined,
      Role.owner => Icons.storefront_outlined,
    };

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _username = TextEditingController();
  final _password = TextEditingController();
  String? _error;
  bool _hide = true;
  bool _busy = false; // waiting for the server

  @override
  void dispose() {
    _username.dispose();
    _password.dispose();
    super.dispose();
  }

  @override
  void initState() {
    super.initState();
    // Explain why the user is back on this page (for example an expired sign-in).
    _error = context.appRead.signedOutReason;
  }

  Future<void> _submit() async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    final error = await context.appRead.login(_username.text, _password.text);
    if (!mounted) return;
    setState(() {
      _busy = false;
      _error = error;
    });
  }

  @override
  Widget build(BuildContext context) {
    final p = Palette.of(context);
    return Scaffold(
      body: Container(
        decoration: const BoxDecoration(
          gradient: LinearGradient(
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
            colors: [Color(0xFF16171B), Color(0xFF1F1410), Color(0xFF4A1806)],
          ),
        ),
        child: Stack(
          children: [
            // Ember glow behind the logo.
            Positioned(
              top: -120,
              left: -80,
              child: Container(
                width: 420,
                height: 420,
                decoration: const BoxDecoration(
                  shape: BoxShape.circle,
                  gradient: RadialGradient(colors: [Color(0x66F97316), Color(0x00F97316)]),
                ),
              ),
            ),
            SafeArea(
              child: Center(
                child: SingleChildScrollView(
                  padding: const EdgeInsets.all(20),
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 420),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        const Row(
                          mainAxisAlignment: MainAxisAlignment.end,
                          children: [LanguageButton(onDark: true), ThemeButton(onDark: true)],
                        ),
                        const SizedBox(height: 8),
                        FadeIn(
                          index: 0,
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              const Pulse(size: 84, color: Color(0xFFF97316), child: LogoMark(size: 56)),
                              const SizedBox(height: 16),
                              const Text(
                                'Firefighter\nSafety Net',
                                style: TextStyle(
                                  color: Colors.white,
                                  fontSize: 34,
                                  fontWeight: FontWeight.w900,
                                  height: 1.05,
                                  letterSpacing: -0.5,
                                ),
                              ),
                              const SizedBox(height: 8),
                              Text(
                                context.t('Detect. Verify. Dispatch.'),
                                style: const TextStyle(
                                  color: Color(0xFFFBBF24),
                                  fontWeight: FontWeight.w700,
                                  letterSpacing: 0.5,
                                ),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(height: 28),
                        FadeIn(
                          index: 1,
                          child: Card(
                            child: Padding(
                              padding: const EdgeInsets.all(20),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.stretch,
                                children: [
                                  Text(context.t('Sign in'),
                                      style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800)),
                                  Text(context.t('For guards, firefighters and site owners.'),
                                      style: TextStyle(color: p.muted)),
                                  const SizedBox(height: 18),
                                  TextField(
                                    controller: _username,
                                    autocorrect: false,
                                    textInputAction: TextInputAction.next,
                                    decoration: InputDecoration(
                                      labelText: context.t('Username'),
                                      prefixIcon: const Icon(Icons.person_outline),
                                    ),
                                  ),
                                  const SizedBox(height: 12),
                                  TextField(
                                    controller: _password,
                                    obscureText: _hide,
                                    onSubmitted: (_) => _submit(),
                                    decoration: InputDecoration(
                                      labelText: context.t('Password'),
                                      prefixIcon: const Icon(Icons.lock_outline),
                                      suffixIcon: IconButton(
                                        icon: Icon(_hide ? Icons.visibility_outlined : Icons.visibility_off_outlined),
                                        onPressed: () => setState(() => _hide = !_hide),
                                      ),
                                    ),
                                  ),
                                  if (_error != null)
                                    Padding(
                                      padding: const EdgeInsets.only(top: 10),
                                      child: Row(
                                        children: [
                                          Icon(Icons.error_outline, size: 18, color: p.fire),
                                          const SizedBox(width: 6),
                                          Expanded(
                                            child: Text(context.t(_error!), style: TextStyle(color: p.fire)),
                                          ),
                                        ],
                                      ),
                                    ),
                                  const SizedBox(height: 18),
                                  SizedBox(
                                    height: 50,
                                    child: FilledButton.icon(
                                      onPressed: _busy ? null : _submit,
                                      icon: _busy
                                          ? const SizedBox(
                                              width: 18,
                                              height: 18,
                                              child: CircularProgressIndicator(strokeWidth: 2),
                                            )
                                          : const Icon(Icons.login),
                                      label: Text(context.t(_busy ? 'Signing in…' : 'Sign in')),
                                    ),
                                  ),
                                  // The free hosting plan puts the website to sleep when nobody
                                  // uses it; say so, so a slow first sign-in doesn't look broken.
                                  if (_busy) ...[
                                    const SizedBox(height: 10),
                                    Text(
                                      context.t('The first sign-in can take up to a minute while the server wakes up.'),
                                      textAlign: TextAlign.center,
                                      style: TextStyle(color: p.muted, fontSize: 12),
                                    ),
                                  ],
                                ],
                              ),
                            ),
                          ),
                        ),
                        if (showDemoAccounts) ...[
                        const SizedBox(height: 24),
                        FadeIn(
                          index: 2,
                          child: Text(
                            context.t('Try a demo account (password: {pw})', {'pw': demoPassword}),
                            style: const TextStyle(color: Colors.white70, fontSize: 13),
                          ),
                        ),
                        const SizedBox(height: 10),
                        FadeIn(
                          index: 3,
                          child: GridView.count(
                            crossAxisCount: 2,
                            shrinkWrap: true,
                            physics: const NeverScrollableScrollPhysics(),
                            mainAxisSpacing: 10,
                            crossAxisSpacing: 10,
                            childAspectRatio: 2.6,
                            children: [
                              for (final u in demoAccounts)
                                Material(
                                  color: Colors.white.withValues(alpha: 0.08),
                                  borderRadius: BorderRadius.circular(14),
                                  child: InkWell(
                                    borderRadius: BorderRadius.circular(14),
                                    onTap: () => setState(() {
                                      _username.text = u.username;
                                      _password.text = demoPassword;
                                      _error = null;
                                    }),
                                    child: Padding(
                                      padding: const EdgeInsets.symmetric(horizontal: 12),
                                      child: Row(
                                        children: [
                                          Icon(roleIcon(u.role), color: const Color(0xFFFBBF24)),
                                          const SizedBox(width: 10),
                                          Expanded(
                                            child: Text(
                                              context.t(u.label),
                                              style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w600),
                                            ),
                                          ),
                                        ],
                                      ),
                                    ),
                                  ),
                                ),
                            ],
                          ),
                        ),
                        ],
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
