import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../core/api/api_error.dart';
import '../../core/money.dart';
import '../../design/components/pills.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';

/// The frame of every V6 WP-H2.5 screen: back pill, header, scrolling body.
class HirePage extends StatelessWidget {
  const HirePage({
    required this.title,
    required this.children,
    this.description,
    super.key,
  });

  final String title;
  final String? description;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => EcomsbdScaffold(
    topBar: GlassTopBar(
      leading: GlassBackPill(onPressed: () => Navigator.of(context).pop()),
      actions: const <Widget>[],
    ),
    child: ListView(
      padding: EdgeInsets.fromLTRB(
        EcomsbdSpacing.page,
        EcomsbdLayout.shellTopPadding(context),
        EcomsbdSpacing.page,
        EcomsbdSpacing.bottomNavClearance,
      ),
      children: <Widget>[
        PageHeader(
          eyebrow: context.tr('mkt.creators.eyebrow'),
          title: title,
          description: description ?? '',
        ),
        for (final child in children) ...<Widget>[
          child,
          const SizedBox(height: EcomsbdSpacing.md),
        ],
      ],
    ),
  );
}

String taka(int paisa) => Money(paisa).format();

/// `YYYY-MM-DD` of an ISO time in Dhaka.
String dhakaDay(String iso) {
  final at = DateTime.tryParse(iso);
  if (at == null) return iso;
  return at
      .toUtc()
      .add(const Duration(hours: 6))
      .toIso8601String()
      .substring(0, 10);
}

/// `YYYY-MM-DD HH:MM` in Dhaka: a reading is only as good as its time.
String dhakaMoment(String iso) {
  final at = DateTime.tryParse(iso);
  if (at == null) return iso;
  return at
      .toUtc()
      .add(const Duration(hours: 6))
      .toIso8601String()
      .substring(0, 16)
      .replaceFirst('T', ' ');
}

/// "3 days left" / "5 hours left" / "Time is up".
String timeLeft(BuildContext context, String iso, {DateTime? now}) {
  final at = DateTime.tryParse(iso);
  if (at == null) return '';
  final ms = at.difference(now ?? DateTime.now()).inMilliseconds;
  if (ms <= 0) return context.tr('hire.w.over');
  final hours = (ms / 3600000).ceil();
  return hours >= 48
      ? context.tr('hire.w.leftDays', <String, Object?>{'n': hours ~/ 24})
      : context.tr('hire.w.leftHours', <String, Object?>{'n': hours});
}

String errorText(Object error) =>
    error is ApiError ? error.displayMessage : '$error';

/// A refused action, said over the page: the button is often far below the top,
/// and what was typed stays where it is.
void showNotDone(BuildContext context, Object error) {
  ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(
      SnackBar(
        duration: const Duration(seconds: 8),
        content: Text('${context.tr('common.notDone')} ${errorText(error)}'),
      ),
    );
}

/// Opens a web address in its own app or the browser. When nothing on the phone
/// can, the address is said, so it can be opened elsewhere.
Future<void> openLink(BuildContext context, String url) async {
  final uri = Uri.tryParse(url);
  var opened = false;
  // The other side sent the address: only a web page, never another app's link.
  if (uri != null && (uri.isScheme('https') || uri.isScheme('http'))) {
    try {
      opened = await launchUrl(uri, mode: LaunchMode.externalApplication);
    } on Exception catch (_) {
      // No app for it: said below.
    }
  }
  if (opened || !context.mounted) return;
  ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(
      SnackBar(
        duration: const Duration(seconds: 8),
        content: Text(
          context.tr('priv.legalOpenError', <String, Object?>{'url': url}),
        ),
      ),
    );
}

/// Copies a link that is there to be shared.
Future<void> copyLink(BuildContext context, String url) async {
  await Clipboard.setData(ClipboardData(text: url));
  if (!context.mounted) return;
  ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(SnackBar(content: Text(context.tr('np.copied'))));
}

/// An address to tap, tall enough for a finger. It opens the page, or with
/// [copy] is copied (and shows the copy icon).
class LinkText extends StatelessWidget {
  const LinkText(this.url, {this.copy = false, super.key});

  final String url;
  final bool copy;

  @override
  Widget build(BuildContext context) => Semantics(
    link: true,
    child: InkWell(
      onTap: () =>
          unawaited(copy ? copyLink(context, url) : openLink(context, url)),
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 48),
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 12),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              Flexible(
                child: Text(
                  url,
                  style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                    color: Theme.of(context).colorScheme.primary,
                  ),
                ),
              ),
              if (copy) ...<Widget>[
                const SizedBox(width: EcomsbdSpacing.sm),
                Icon(
                  Icons.copy,
                  size: 18,
                  color: Theme.of(context).colorScheme.primary,
                ),
              ],
            ],
          ),
        ),
      ),
    ),
  );
}

/// A label over a link: a long address gets the whole width.
class HireLink extends StatelessWidget {
  const HireLink(this.label, this.url, {this.copy = false, super.key});

  final String label;
  final String url;
  final bool copy;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(top: 2),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(label, style: Theme.of(context).textTheme.bodySmall),
        LinkText(url, copy: copy),
      ],
    ),
  );
}

/// A label and its value on one line that wraps on a narrow phone.
class HireLine extends StatelessWidget {
  const HireLine(this.label, this.value, {super.key});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 2),
    child: Wrap(
      spacing: EcomsbdSpacing.sm,
      children: <Widget>[
        Text(label, style: Theme.of(context).textTheme.bodySmall),
        Text(value, style: Theme.of(context).textTheme.bodyMedium),
      ],
    ),
  );
}
