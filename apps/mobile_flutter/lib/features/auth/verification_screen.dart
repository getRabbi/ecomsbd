import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/auth/email_code.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import 'auth_error.dart';
import 'email_auth_screen.dart';
import 'login_parts.dart';

/// The code from the e-mail: it confirms a new account, or logs in (D17, D24).
class VerificationScreen extends ConsumerStatefulWidget {
  const VerificationScreen({
    required this.onContinue,
    this.onRegister,
    this.token,
    super.key,
  });

  final VoidCallback onContinue;

  /// "Change" under a new account's address goes back to sign-up.
  final VoidCallback? onRegister;
  final String? token;

  @override
  ConsumerState<VerificationScreen> createState() => _VerificationScreenState();
}

class _VerificationScreenState extends ConsumerState<VerificationScreen> {
  bool _verified = false;
  bool _resent = false;
  String? _problem;
  int _remaining = EmailCode.resendCooldownSeconds;
  Timer? _timer;

  /// The emailed code. Lives in this field only: never stored or logged.
  final _code = TextEditingController();
  final _focus = FocusNode();

  @override
  void initState() {
    super.initState();
    // The first code left a moment ago; the next may after a minute.
    if (widget.token == null) _countDown();
  }

  @override
  void dispose() {
    _timer?.cancel();
    _code.dispose();
    _focus.dispose();
    super.dispose();
  }

  void _countDown() {
    _remaining = EmailCode.resendCooldownSeconds;
    _timer?.cancel();
    _timer = Timer.periodic(const Duration(seconds: 1), (timer) {
      setState(() => _remaining--);
      if (_remaining <= 0) timer.cancel();
    });
  }

  Future<void> _verifyCode() async {
    final typed = EmailCode.normalize(_code.text).length;
    if (typed != EmailCode.length) {
      setState(
        () => _problem = context.tr('code.short', {'n': inWords(typed)}),
      );
      _focus.requestFocus();
      return;
    }
    final ok = await ref
        .read(authControllerProvider.notifier)
        .verifyEmailCode(_code.text);
    // On success the router moves on by itself, as after any login.
    if (mounted && !ok) _focus.requestFocus();
  }

  Future<void> _resend(String email) async {
    final controller = ref.read(authControllerProvider.notifier);
    final ok = await (ref.read(authControllerProvider).codeLogin
        ? controller.requestLoginCode(email)
        : controller.resendVerification(email));
    if (!mounted || !ok) return;
    setState(() {
      _resent = true;
      _countDown();
    });
  }

  Future<void> _verify() async {
    final ok = await ref
        .read(authControllerProvider.notifier)
        .verifyEmail(widget.token!);
    if (mounted && ok) setState(() => _verified = true);
  }

  void _leave({bool change = false}) {
    final logsIn = ref.read(authControllerProvider).codeLogin;
    ref.read(authControllerProvider.notifier).continueAfterVerification();
    (change && !logsIn
        ? widget.onRegister ?? widget.onContinue
        : widget.onContinue)();
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(authControllerProvider);
    final email = state.verificationEmail;
    final logsIn = state.codeLogin;
    if (widget.token != null || email == null) return _link(context);
    return AuthPage(
      title: context.tr('code.title'),
      line: context.tr(logsIn ? 'code.sentIf' : 'code.sent', {'email': email}),
      children: [
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: TextButton(
            key: const Key('code-change'),
            onPressed: state.isBusy ? null : () => _leave(change: true),
            child: Text(context.tr('code.change')),
          ),
        ),
        AutofillGroup(
          child: TextField(
            key: const Key('code-box'),
            controller: _code,
            focusNode: _focus,
            autofocus: true,
            keyboardType: TextInputType.number,
            autofillHints: const <String>[AutofillHints.oneTimeCode],
            inputFormatters: const <TextInputFormatter>[EmailCodeFormatter()],
            maxLength: EmailCode.maxLength,
            textAlign: TextAlign.center,
            style: const TextStyle(fontSize: 26, letterSpacing: 6),
            enabled: !state.isBusy,
            decoration: InputDecoration(
              labelText: context.tr('code.label'),
              errorText:
                  _problem ??
                  switch (state.error) {
                    final error? when error.details?['seconds'] == null =>
                      authErrorMessage(context, error),
                    _ => null,
                  },
              errorMaxLines: 3,
              counterText: '',
            ),
            onChanged: (_) {
              if (_problem != null) setState(() => _problem = null);
              ref.read(authControllerProvider.notifier).clearError();
            },
            onSubmitted: (_) => _verifyCode(),
          ),
        ),
        if (state.error?.details?['seconds'] case final int seconds)
          WaitLine(seconds, key: ObjectKey(state.error)),
        const SizedBox(height: EcomsbdSpacing.md),
        FilledButton(
          key: const Key('code-submit'),
          onPressed: state.isBusy ? null : _verifyCode,
          child: state.isBusy
              ? const EcomsLogoLoader(size: 28)
              : Text(context.tr(logsIn ? 'login.go' : 'code.confirm')),
        ),
        const SizedBox(height: EcomsbdSpacing.sm),
        OutlinedButton(
          key: const Key('code-again'),
          onPressed: state.isBusy || _remaining > 0
              ? null
              : () => _resend(email),
          child: Text(
            _remaining > 0
                ? context.tr('code.againIn', {'n': inWords(_remaining)})
                : context.tr('code.again'),
          ),
        ),
        if (_resent)
          Semantics(
            liveRegion: true,
            child: Text(context.tr('code.againDone')),
          ),
        const SizedBox(height: EcomsbdSpacing.md),
        Text(
          '${context.tr('code.nothing')} ${context.tr('code.spam')}'
          '${logsIn ? '' : ' ${context.tr('code.exists')}'}',
          style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
        ),
        TextButton(
          onPressed: state.isBusy ? null : _leave,
          child: Text(context.tr(logsIn ? 'code.usePassword' : 'reset.back')),
        ),
      ],
    );
  }

  /// A confirmation link of an older e-mail, or this page with nothing pending.
  Widget _link(BuildContext context) {
    final state = ref.watch(authControllerProvider);
    return AuthPage(
      title: context.tr(_verified ? 'auth.verifiedTitle' : 'auth.verifyTitle'),
      children: [
        if (_verified)
          Text(context.tr('auth.verifiedBody'))
        else if (widget.token != null)
          FilledButton(
            onPressed: state.isBusy ? null : _verify,
            child: Text(context.tr('auth.verifyButton')),
          ),
        if (state.error != null) AuthProblem(error: state.error!),
        const SizedBox(height: EcomsbdSpacing.lg),
        TextButton(
          onPressed: state.isBusy ? null : _leave,
          child: Text(
            context.tr(state.isSignedIn ? 'auth.continueToShop' : 'reset.back'),
          ),
        ),
      ],
    );
  }
}

class SelectShopScreen extends ConsumerWidget {
  const SelectShopScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(authControllerProvider);
    return AuthPage(
      title: context.tr('auth.chooseShop'),
      children: [
        for (final shop in state.profile?.tenants ?? [])
          ListTile(
            title: Text(shop.name),
            trailing: const Icon(Icons.chevron_right),
            enabled: !state.isBusy,
            onTap: () async {
              await ref
                  .read(authControllerProvider.notifier)
                  .selectShop(shop.id);
            },
          ),
        if (state.error != null) Text(authErrorMessage(context, state.error!)),
        TextButton(
          onPressed: state.isBusy
              ? null
              : () async {
                  await ref.read(authControllerProvider.notifier).signOut();
                },
          child: Text(context.tr('common.signOut')),
        ),
      ],
    );
  }
}
