import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:sign_in_with_apple/sign_in_with_apple.dart';

import '../../app/providers.dart';
import '../../core/env.dart';
import '../../data/auth/login_rules.dart';
import '../../data/auth/provider_sign_in.dart';
import '../../design/components/pills.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../l10n/language_picker.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../shared/responsive.dart';
import 'login_parts.dart';

enum EmailAuthMode { login, register, forgotPassword, resetPassword }

/// Log in, create an account, ask for a reset link, choose a new password: the
/// same words and the same order as the web's pages.
class EmailAuthScreen extends ConsumerStatefulWidget {
  const EmailAuthScreen({
    this.mode = EmailAuthMode.login,
    this.resetToken,
    this.onSignIn,
    this.onCreateAccount,
    this.onForgotPassword,
    this.onPhoneLogin,
    this.onDone,
    this.codeLogin = Env.emailCodeLoginEnabled,
    super.key,
  });

  final EmailAuthMode mode;
  final String? resetToken;
  final VoidCallback? onSignIn;
  final VoidCallback? onCreateAccount;
  final VoidCallback? onForgotPassword;
  final VoidCallback? onPhoneLogin;

  /// The new password is saved and this phone is logged in.
  final VoidCallback? onDone;

  /// "Email me a code instead" is offered (D17).
  final bool codeLogin;

  @override
  ConsumerState<EmailAuthScreen> createState() => _EmailAuthScreenState();
}

class _EmailAuthScreenState extends ConsumerState<EmailAuthScreen> {
  final _email = TextEditingController();
  final _password = TextEditingController();
  final _emailFocus = FocusNode();
  final _passwordFocus = FocusNode();
  bool _sent = false;
  bool _logOutOthers = true;
  SignupRole? _role;

  /// What is missing, under its box (D16).
  String? _roleProblem;
  String? _emailProblem;
  String? _passwordProblem;

  /// Wrong passwords in a row: after three, Google and the code come first (D18).
  int _wrong = 0;
  String? _lastWay;

  bool get _login => widget.mode == EmailAuthMode.login;
  bool get _register => widget.mode == EmailAuthMode.register;
  bool get _forgot => widget.mode == EmailAuthMode.forgotPassword;
  bool get _reset => widget.mode == EmailAuthMode.resetPassword;

  @override
  void initState() {
    super.initState();
    if (_login) {
      unawaited(
        lastWay().then((way) {
          if (mounted && way != null) setState(() => _lastWay = way);
        }),
      );
    }
  }

  @override
  void dispose() {
    _email.dispose();
    _password.dispose();
    _emailFocus.dispose();
    _passwordFocus.dispose();
    super.dispose();
  }

  /// False, with a word under the box and the keyboard in it, when something
  /// is missing.
  bool _complete({bool password = true}) {
    final role = _register && _role == null
        ? context.tr('signup.noRole')
        : null;
    final email = !_reset && !emailOk(_email.text)
        ? context.tr('login.fullEmail')
        : null;
    final secret = _forgot || !password
        ? null
        : _login
        ? _password.text.isEmpty
              ? context.tr(
                  widget.codeLogin
                      ? 'login.noPasswordCode'
                      : 'login.noPassword',
                )
              : null
        : passwordLeft(_password.text) > 0
        ? context.tr('login.tooShort')
        : null;
    setState(() {
      _roleProblem = role;
      _emailProblem = email;
      _passwordProblem = secret;
    });
    if (role != null) {
      FocusScope.of(context).unfocus();
    } else if (email != null) {
      _emailFocus.requestFocus();
    } else if (secret != null) {
      _passwordFocus.requestFocus();
    }
    return role == null && email == null && secret == null;
  }

  Future<void> _submit() async {
    if (!_complete()) return;
    FocusScope.of(context).unfocus();
    final controller = ref.read(authControllerProvider.notifier);
    final ok = await switch (widget.mode) {
      EmailAuthMode.login => controller.login(_email.text, _password.text),
      EmailAuthMode.register => controller.register(
        _email.text,
        _password.text,
        role: _role,
      ),
      EmailAuthMode.forgotPassword => controller.forgotPassword(_email.text),
      EmailAuthMode.resetPassword => controller.resetPassword(
        widget.resetToken!,
        _password.text,
        logOutOthers: _logOutOthers,
      ),
    };
    if (ok && _login) unawaited(keepLastWay('email'));
    if (!mounted) return;
    if (ok) {
      if (_forgot) setState(() => _sent = true);
      if (_reset) widget.onDone?.call();
      return;
    }
    final code = ref.read(authControllerProvider).error?.code;
    if (code == 'INVALID_CREDENTIALS') setState(() => _wrong++);
    if (code == 'WEAK_PASSWORD') {
      controller.clearError();
      setState(() => _passwordProblem = context.tr('login.weak'));
      _passwordFocus.requestFocus();
    }
  }

  Future<void> _sendCode() async {
    if (!emailOk(_email.text)) {
      setState(() {
        _passwordProblem = null;
        _emailProblem = context.tr('login.emailFirst');
      });
      _emailFocus.requestFocus();
      return;
    }
    FocusScope.of(context).unfocus();
    await ref
        .read(authControllerProvider.notifier)
        .requestLoginCode(_email.text);
  }

  Future<void> _provider(SignInProvider provider) async {
    if (_register && _role == null) {
      setState(() => _roleProblem = context.tr('signup.noRole'));
      return;
    }
    FocusScope.of(context).unfocus();
    final ok = await ref
        .read(authControllerProvider.notifier)
        .signInWithProvider(provider, role: _role);
    if (ok) unawaited(keepLastWay(provider.name));
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(authControllerProvider);
    final busy = state.isBusy;
    if (_forgot && _sent) return _linkSent(context);
    if (_reset && (widget.resetToken?.isEmpty ?? true)) {
      return AuthPage(
        title: context.tr('fresh.oldTitle'),
        children: [
          FilledButton(
            onPressed: widget.onForgotPassword,
            child: Text(context.tr('fresh.ask')),
          ),
          TextButton(
            onPressed: widget.onSignIn,
            child: Text(context.tr('reset.back')),
          ),
        ],
      );
    }
    final code = TextButton(
      key: const Key('auth-code'),
      onPressed: busy ? null : _sendCode,
      child: Text(context.tr('login.codeInstead')),
    );
    return AuthPage(
      title: context.tr(switch (widget.mode) {
        EmailAuthMode.login => 'login.title',
        EmailAuthMode.register => 'signup.title',
        EmailAuthMode.forgotPassword => 'reset.title',
        EmailAuthMode.resetPassword => 'fresh.title',
      }),
      line: _forgot ? context.tr('reset.line') : null,
      children: [
        if (_register) ...[
          RoleCards(
            picked: _role,
            problem: _roleProblem,
            onPick: busy
                ? null
                : (role) => setState(() {
                    _role = role;
                    _roleProblem = null;
                  }),
          ),
          const SizedBox(height: EcomsbdSpacing.md),
        ],
        if (_login && _wrong >= 3) ...[
          Semantics(
            liveRegion: true,
            child: Text(
              context.tr('login.still'),
              key: const Key('auth-still'),
              style: EcomsbdType.bodyStrong,
            ),
          ),
          const SizedBox(height: EcomsbdSpacing.sm),
        ],
        if (_login || _register) ...[
          ..._providers(context, busy),
          if (_login && _wrong >= 3 && widget.codeLogin) code,
          Padding(
            padding: const EdgeInsets.symmetric(vertical: EcomsbdSpacing.md),
            child: Center(child: Text(context.tr('login.or'))),
          ),
        ],
        AutofillGroup(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (!_reset) ...[
                EmailBox(
                  controller: _email,
                  focusNode: _emailFocus,
                  enabled: !busy,
                  problem: _emailProblem,
                  last: _forgot,
                  onChanged: () => setState(() => _emailProblem = null),
                  onDone: _submit,
                ),
                const SizedBox(height: EcomsbdSpacing.md),
              ],
              if (!_forgot)
                PasswordBox(
                  controller: _password,
                  focusNode: _passwordFocus,
                  enabled: !busy,
                  label: context.tr(
                    _login
                        ? 'login.password'
                        : _register
                        ? 'signup.password'
                        : 'fresh.label',
                  ),
                  fresh: !_login,
                  problem: _passwordProblem,
                  onChanged: () => setState(() => _passwordProblem = null),
                  onDone: _submit,
                ),
              if (_login)
                Align(
                  alignment: AlignmentDirectional.centerEnd,
                  child: TextButton(
                    onPressed: busy ? null : widget.onForgotPassword,
                    child: Text(context.tr('login.forgot')),
                  ),
                ),
              if (_reset)
                TickLine(
                  key: const Key('auth-others'),
                  value: _logOutOthers,
                  text: context.tr('fresh.others'),
                  onChanged: busy
                      ? null
                      : (on) => setState(() => _logOutOthers = on),
                ),
            ],
          ),
        ),
        // After three the line above says it, with what to do instead.
        if (state.error != null &&
            !(_wrong >= 3 && state.error!.code == 'INVALID_CREDENTIALS')) ...[
          const SizedBox(height: EcomsbdSpacing.sm),
          AuthProblem(error: state.error!),
        ],
        SizedBox(height: _login ? EcomsbdSpacing.xs : EcomsbdSpacing.lg),
        FilledButton(
          key: const Key('auth-submit'),
          onPressed: busy ? null : _submit,
          child: busy
              ? const EcomsLogoLoader(size: 28)
              : Text(
                  context.tr(switch (widget.mode) {
                    EmailAuthMode.login => 'login.go',
                    EmailAuthMode.register => 'signup.go',
                    EmailAuthMode.forgotPassword => 'reset.go',
                    EmailAuthMode.resetPassword => 'fresh.go',
                  }),
                ),
        ),
        if (_register) ...[
          const SizedBox(height: EcomsbdSpacing.sm),
          const AgreeLine(),
        ],
        if (_login) ...[
          if (_wrong < 3 && widget.codeLogin) code,
          Asked(
            question: context.tr('login.isNew'),
            answer: context.tr('login.create'),
            onPressed: busy ? null : widget.onCreateAccount,
          ),
          if (Env.phoneOtpLoginEnabled)
            TextButton(
              onPressed: busy ? null : widget.onPhoneLogin,
              child: Text(context.tr('auth.signInWithPhone')),
            ),
        ] else if (_register)
          Asked(
            question: context.tr('signup.have'),
            answer: context.tr('login.go'),
            onPressed: busy ? null : widget.onSignIn,
          )
        else ...[
          if (_forgot && widget.codeLogin) ...[
            const SizedBox(height: EcomsbdSpacing.md),
            Text(
              '${context.tr('reset.hurry')} ${context.tr('reset.hurryLine')}',
              style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
            ),
            code,
          ],
          TextButton(
            onPressed: busy ? null : widget.onSignIn,
            child: Text(context.tr('reset.back')),
          ),
        ],
      ],
    );
  }

  List<Widget> _providers(BuildContext context, bool busy) => [
    if (_lastWay == SignInProvider.google.name) const LastTime(),
    OutlinedButton(
      onPressed: busy ? null : () => _provider(SignInProvider.google),
      child: Text(context.tr('login.google')),
    ),
    const SizedBox(height: EcomsbdSpacing.sm),
    if (Env.appleSignInEnabled) ...[
      if (_lastWay == SignInProvider.apple.name) const LastTime(),
      // Apple's own button: App Review holds its artwork and wording, which a
      // Material icon does not meet.
      SignInWithAppleButton(
        key: const Key('auth-apple'),
        text: context.tr('login.apple'),
        style: SignInWithAppleButtonStyle.whiteOutlined,
        onPressed: () {
          if (!busy) _provider(SignInProvider.apple);
        },
      ),
    ],
  ];

  Widget _linkSent(BuildContext context) => AuthPage(
    title: context.tr('reset.sentTitle'),
    line: context.tr('reset.sentIf', {'email': _email.text.trim()}),
    children: [
      Text(context.tr('reset.same')),
      const SizedBox(height: EcomsbdSpacing.xs),
      Text(
        '${context.tr('code.nothing')} ${context.tr('code.spam')}',
        style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
      ),
      const SizedBox(height: EcomsbdSpacing.lg),
      OutlinedButton(
        onPressed: () => setState(() => _sent = false),
        child: Text(context.tr('reset.another')),
      ),
      TextButton(
        onPressed: widget.onSignIn,
        child: Text(context.tr('reset.back')),
      ),
    ],
  );
}

class AuthPage extends StatelessWidget {
  const AuthPage({
    required this.title,
    required this.children,
    this.line,
    this.bare = false,
    super.key,
  });
  final String title;

  /// One sentence under the title.
  final String? line;

  /// The children bring their own card.
  final bool bare;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => EcomsbdScaffold(
    child: ContentWidthLimit(
      // LayoutBuilder measures the viewport the scaffold actually left us —
      // inside the status-bar safe area, and shorter again once the keyboard
      // is open. The auth block is centred in that, so it balances on a short
      // screen and on a tall one without a single fixed offset.
      child: LayoutBuilder(
        builder: (context, constraints) {
          const gutter = EcomsbdSpacing.lg;
          return SingleChildScrollView(
            padding: const EdgeInsets.all(gutter),
            child: ConstrainedBox(
              constraints: BoxConstraints(
                minHeight: constraints.maxHeight - gutter * 2,
              ),
              child: Column(
                // Centre the block; it grows past the viewport and scrolls
                // when the copy is long or the keyboard takes the bottom half.
                mainAxisAlignment: MainAxisAlignment.center,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  // Branding stays at the top of the auth content, with the
                  // language control beside it: a seller has to be able to
                  // switch language before they have an account.
                  const Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Flexible(child: BrandPill()),
                      LanguageTogglePill(),
                    ],
                  ),
                  const SizedBox(height: EcomsbdSpacing.xl),
                  Semantics(
                    header: true,
                    child: Text(title, style: EcomsbdType.pageTitle),
                  ),
                  if (line != null) ...[
                    const SizedBox(height: EcomsbdSpacing.xs),
                    Text(
                      line!,
                      style: EcomsbdType.body.copyWith(
                        color: EcomsbdColors.muted,
                      ),
                    ),
                  ],
                  const SizedBox(height: EcomsbdSpacing.lg),
                  if (bare)
                    ...children
                  else
                    StrongGlassCard(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: children,
                      ),
                    ),
                ],
              ),
            ),
          );
        },
      ),
    ),
  );
}
