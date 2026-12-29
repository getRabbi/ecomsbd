import 'package:flutter/material.dart';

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
