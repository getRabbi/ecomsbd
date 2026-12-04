import 'package:flutter/material.dart';

import '../../core/money.dart';
import '../../data/market/money.dart';
import '../../design/components/seller_blocks.dart';
import '../../l10n/app_strings.dart';

/// One weekly statement as a row: amount, the other side, state and due date.
ListCardRow statementRow(
  BuildContext context,
  Statement statement, {
  required VoidCallback onTap,
}) {
  final due = statement.dueAt == null
      ? ''
      : MaterialLocalizations.of(
          context,
        ).formatShortDate(statement.dueAt!.toLocal());
  return ListCardRow(
    icon: statement.state == 'SETTLED'
        ? Icons.check_circle_outline_rounded
        : Icons.receipt_long_outlined,
    title:
        '${Money(statement.amountPaisa).format()} · ${context.tr('money.state.${statement.state}')}',
    subtitle: <String>[
      if (statement.counterpart.isNotEmpty) statement.counterpart,
      if (canMarkPaid(statement.state))
        context.tr('money.due', <String, Object?>{'date': due}),
      if (statement.clawbackPaisa > 0)
        context.tr('money.clawback', <String, Object?>{
          'amount': Money(statement.clawbackPaisa).format(),
        }),
    ].join(' · '),
    onTap: onTap,
  );
}
