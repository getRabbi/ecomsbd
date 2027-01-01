import 'dart:async';

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../core/api/api_error.dart';
import '../../core/env.dart';
import '../../data/auth/login_rules.dart';
import '../../data/market/market_v2.dart' show inDigits;
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import 'auth_error.dart';

/// The boxes and lines login, sign-up, the code and the new password share.

/// A number as the reader writes it.
String inWords(Object value) =>
    inDigits(value, bangla: activeAppLocale == AppLocale.bn);

const _lastWayKey = 'login.lastWay';

/// How somebody got in last on this phone: `email`, `google` or `apple` (D20).
Future<String?> lastWay() async {
  try {
    return (await SharedPreferences.getInstance()).getString(_lastWayKey);
  } on Object {
    return null;
  }
}

Future<void> keepLastWay(String way) async {
  try {
    await (await SharedPreferences.getInstance()).setString(_lastWayKey, way);
  } on Object {
    // Only a mark on a button.
  }
}

/// Opens a page of the public site, in the reader's language.
Future<void> openSitePage(String path) async {
  try {
    await launchUrl(
      Uri.https(
        Env.legalPagesHost,
        activeAppLocale == AppLocale.bn ? '$path/bn' : path,
      ),
      mode: LaunchMode.externalApplication,
    );
  } on Object {
    // No browser on this phone.
  }
}

class EmailBox extends StatelessWidget {
  const EmailBox({
    required this.controller,
    required this.focusNode,
    required this.enabled,
    required this.onChanged,
    required this.onDone,
    this.problem,
    this.last = false,
    super.key,
  });

  final TextEditingController controller;
  final FocusNode focusNode;
  final bool enabled;
  final VoidCallback onChanged;
  final VoidCallback onDone;
  final String? problem;

  /// The only box: the keyboard's button sends.
  final bool last;

  @override
  Widget build(BuildContext context) {
    final meant = meantEmail(controller.text);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        TextField(
          key: const Key('auth-email'),
          controller: controller,
          focusNode: focusNode,
          enabled: enabled,
          keyboardType: TextInputType.emailAddress,
          autofillHints: const [AutofillHints.email],
          autocorrect: false,
          textCapitalization: TextCapitalization.none,
          textInputAction: last ? TextInputAction.done : TextInputAction.next,
          decoration: InputDecoration(
            labelText: context.tr('login.email'),
            errorText: problem,
            errorMaxLines: 3,
          ),
          onChanged: (_) => onChanged(),
          onSubmitted: last ? (_) => onDone() : null,
        ),
        if (meant != null)
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: TextButton(
              key: const Key('auth-meant'),
              onPressed: () {
                controller.text = meant;
                onChanged();
              },
              child: Text(context.tr('login.meant', {'email': meant})),
            ),
          ),
      ],
    );
  }
}

class PasswordBox extends StatefulWidget {
  const PasswordBox({
    required this.controller,
    required this.focusNode,
    required this.enabled,
    required this.label,
    required this.onChanged,
    required this.onDone,
    this.fresh = false,
    this.problem,
    super.key,
  });

  final TextEditingController controller;
  final FocusNode focusNode;
  final bool enabled;
  final String label;
  final VoidCallback onChanged;
  final VoidCallback onDone;

  /// A new password: the box counts down to eight (D23).
  final bool fresh;
  final String? problem;

  @override
  State<PasswordBox> createState() => _PasswordBoxState();
}

class _PasswordBoxState extends State<PasswordBox> {
  bool _shown = false;

  @override
  Widget build(BuildContext context) {
    final left = passwordLeft(widget.controller.text);
    return TextField(
      key: const Key('auth-password'),
      controller: widget.controller,
      focusNode: widget.focusNode,
      enabled: widget.enabled,
      obscureText: !_shown,
      autocorrect: false,
      enableSuggestions: false,
      autofillHints: [
        widget.fresh ? AutofillHints.newPassword : AutofillHints.password,
      ],
      textInputAction: TextInputAction.done,
      decoration: InputDecoration(
        labelText: widget.label,
        errorText: widget.problem,
        errorMaxLines: 3,
        helperText: !widget.fresh
            ? null
            : widget.controller.text.isEmpty
            ? context.tr('login.atLeast')
            : left > 0
            ? context.tr('login.moreToGo', {'n': inWords(left)})
            : context.tr('login.longEnough'),
        suffixIcon: TextButton(
          onPressed: () => setState(() => _shown = !_shown),
          child: Text(context.tr(_shown ? 'login.hide' : 'login.show')),
        ),
      ),
      onChanged: (_) => widget.onChanged(),
      onSubmitted: (_) => widget.onDone(),
    );
  }
}

/// "I sell products" and "I create content" (D21).
class RoleCards extends StatelessWidget {
  const RoleCards({
    required this.onPick,
    this.picked,
    this.problem,
    this.asked = true,
    super.key,
  });

  final ValueChanged<SignupRole>? onPick;
  final SignupRole? picked;
  final String? problem;

  /// The question stands above the cards; not where the page's title asks it.
  final bool asked;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      if (asked) ...[
        Text(context.tr('signup.role'), style: EcomsbdType.label),
        const SizedBox(height: EcomsbdSpacing.xs),
      ],
      for (final role in SignupRole.values) ...[
        Semantics(
          button: true,
          selected: picked == role,
          child: InkWell(
            key: Key('role-${role.name}'),
            borderRadius: EcomsbdRadii.row,
            onTap: onPick == null ? null : () => onPick!(role),
            child: Ink(
              padding: const EdgeInsets.symmetric(
                horizontal: EcomsbdSpacing.md,
                vertical: EcomsbdSpacing.sm,
              ),
              decoration: BoxDecoration(
                color: picked == role ? EcomsbdColors.peach : Colors.white,
                borderRadius: EcomsbdRadii.row,
                border: Border.all(
                  color: picked == role
                      ? EcomsbdColors.orange
                      : EcomsbdColors.line,
                  width: 2,
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    context.tr('signup.${role.name}'),
                    style: EcomsbdType.bodyStrong,
                  ),
                  Text(
                    context.tr('signup.${role.name}Line'),
                    style: EcomsbdType.caption.copyWith(
                      color: EcomsbdColors.muted,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
        const SizedBox(height: EcomsbdSpacing.xs),
      ],
      if (problem != null) Missing(problem!),
    ],
  );
}

/// What is missing, in red under what it is about.
class Missing extends StatelessWidget {
  const Missing(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: 6),
    child: Semantics(
      liveRegion: true,
      child: Text(
        text,
        style: EcomsbdType.caption.copyWith(color: EcomsbdColors.red),
      ),
    ),
  );
}

/// A box to tick, with its sentence.
class TickLine extends StatelessWidget {
  const TickLine({
    required this.value,
    required this.text,
    required this.onChanged,
    super.key,
  });

  final bool value;
  final String text;
  final ValueChanged<bool>? onChanged;

  @override
  Widget build(BuildContext context) => Material(
    type: MaterialType.transparency,
    child: CheckboxListTile(
      value: value,
      contentPadding: EdgeInsets.zero,
      controlAffinity: ListTileControlAffinity.leading,
      onChanged: onChanged == null ? null : (on) => onChanged!(on ?? false),
      title: Text(text, style: EcomsbdType.body),
    ),
  );
}

/// Above the button somebody used last time on this phone.
class LastTime extends StatelessWidget {
  const LastTime({super.key});

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 4),
    child: Text(
      context.tr('login.lastTime'),
      key: const Key('auth-last'),
      style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
    ),
  );
}

/// "New here? Create an account".
class Asked extends StatelessWidget {
  const Asked({
    required this.question,
    required this.answer,
    required this.onPressed,
    super.key,
  });

  final String question;
  final String answer;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) => Wrap(
    alignment: WrapAlignment.center,
    crossAxisAlignment: WrapCrossAlignment.center,
    children: [
      Text(question),
      TextButton(onPressed: onPressed, child: Text(answer)),
    ],
  );
}

/// "By going on you accept the Terms and the Privacy policy."
class AgreeLine extends StatefulWidget {
  const AgreeLine({super.key});

  @override
  State<AgreeLine> createState() => _AgreeLineState();
}

class _AgreeLineState extends State<AgreeLine> {
  late final _terms = TapGestureRecognizer()
    ..onTap = () => unawaited(openSitePage('/terms'));
  late final _privacy = TapGestureRecognizer()
    ..onTap = () => unawaited(openSitePage('/privacy-policy'));

  @override
  void dispose() {
    _terms.dispose();
    _privacy.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final text = context.tr('signup.agree');
    TextSpan link(String key, TapGestureRecognizer tap) => TextSpan(
      text: context.tr(key),
      style: const TextStyle(decoration: TextDecoration.underline),
      recognizer: tap,
    );
    final [before, rest] = text.split('{terms}');
    final [between, after] = rest.split('{privacy}');
    return Text.rich(
      TextSpan(
        style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
        children: [
          TextSpan(text: before),
          link('signup.terms', _terms),
          TextSpan(text: between),
          link('signup.privacy', _privacy),
          TextSpan(text: after),
        ],
      ),
    );
  }
}

/// What went wrong, in our words, with the code a tester can name. Too many
/// tries counts down instead (D28).
class AuthProblem extends StatelessWidget {
  const AuthProblem({required this.error, super.key});

  final ApiError error;

  @override
  Widget build(BuildContext context) {
    final seconds = error.details?['seconds'];
    if (seconds is int) return WaitLine(seconds, key: ObjectKey(error));
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Missing(authErrorMessage(context, error)),
        if (authErrorDiagnostic(error) case final code?)
          SelectableText(
            context.tr('autherr.diagnostic', {'code': code}),
            key: const Key('auth-error-diagnostic'),
            style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
          ),
      ],
    );
  }
}

/// "Too many tries. Please wait 45 seconds.", counting.
class WaitLine extends StatefulWidget {
  const WaitLine(this.seconds, {super.key});

  final int seconds;

  @override
  State<WaitLine> createState() => _WaitLineState();
}

class _WaitLineState extends State<WaitLine> {
  late int _left = widget.seconds;
  late final Timer _timer = Timer.periodic(const Duration(seconds: 1), (timer) {
    setState(() => _left--);
    if (_left <= 0) timer.cancel();
  });

  @override
  void initState() {
    super.initState();
    _timer.isActive;
  }

  @override
  void dispose() {
    _timer.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => _left > 0
      ? Missing(context.tr('login.wait', {'n': inWords(_left)}))
      : const SizedBox.shrink();
}
