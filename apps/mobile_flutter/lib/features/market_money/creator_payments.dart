import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../core/money.dart';
import '../../data/market/money.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../creator_studio/studio_page.dart';
import '../market_v2/mv_ui.dart';
import '../market_v2/profile_parts.dart' show openLink;
import 'method_parts.dart';
import 'payout_method_screen.dart';
import 'statement_tile.dart';

/// The shops' statements in the Earnings tab (V5 §5.3.7, WP-M4.5): where the money is sent,
/// then each week's sum with **Received** / **Not received** (a NON_PAYMENT dispute).
/// Nothing while the money side cannot load.
class CreatorPaymentsSection extends ConsumerWidget {
  const CreatorPaymentsSection({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final summary = ref.watch(moneySummaryProvider).asData?.value;
    if (summary == null) return const SizedBox.shrink();
    final answer = ref.watch(statementsProvider);
    final statements = answer.valueOrNull;
    return MvColumn(
      children: <Widget>[
        MvPanel(
          children: <Widget>[
            MethodLine(
              masked: summary.receiveSet ? summary.receiveMasked ?? '' : null,
              hint: context.tr(
                summary.receiveSet
                    ? summary.held
                          ? 'pm.sub'
                          : 'pm.subDue'
                    : 'pm.noneHint',
              ),
              action: summary.receiveSet
                  ? null
                  : context.tr('wd.act.addMethod'),
              onChange: () => unawaited(
                openStudio<void>(context, const PayoutMethodScreen()),
              ),
            ),
          ],
        ),
        GroupTitle(context.tr('money.creator.statements')),
        if (statements == null)
          answer.hasError
              ? MvError(
                  answer.error!,
                  onRetry: () => ref.invalidate(statementsProvider),
                )
              : const MvWait(height: 160)
        else if (statements.isEmpty)
          MvPanel(
            children: <Widget>[
              StudioNothing(context.tr('money.creator.statementsEmpty')),
            ],
          )
        else
          ListCard(
            children: <Widget>[
              for (final statement in statements.take(20))
                statementRow(
                  context,
                  statement,
                  onTap: canConfirm(statement.state)
                      ? () =>
                            unawaited(_answer(context, ref, statement, summary))
                      : () {},
                ),
            ],
          ),
      ],
    );
  }

  Future<void> _answer(
    BuildContext context,
    WidgetRef ref,
    Statement statement,
    MoneySummary summary,
  ) {
    return showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (_) => _AnswerSheet(statement: statement, summary: summary),
    );
  }
}

class _AnswerSheet extends ConsumerStatefulWidget {
  const _AnswerSheet({required this.statement, required this.summary});

  final Statement statement;
  final MoneySummary summary;

  @override
  ConsumerState<_AnswerSheet> createState() => _AnswerSheetState();
}

class _AnswerSheetState extends ConsumerState<_AnswerSheet> {
  final _why = TextEditingController();
  String? _message;
  bool _busy = false;

  @override
  void dispose() {
    _why.dispose();
    super.dispose();
  }

  Future<void> _run(Future<void> Function(MoneyRepository) action) async {
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      await action(ref.read(moneyRepositoryProvider));
      ref.invalidate(statementsProvider);
      if (mounted) Navigator.of(context).pop();
    } on ApiError catch (error) {
      if (mounted) setState(() => _message = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final statement = widget.statement;
    return Padding(
      padding: EdgeInsets.fromLTRB(
        EcomsbdSpacing.page,
        EcomsbdSpacing.md,
        EcomsbdSpacing.page,
        MediaQuery.viewInsetsOf(context).bottom + EcomsbdSpacing.md,
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(
            '${Money(statement.amountPaisa).format()} · ${statement.counterpart}',
            style: EcomsbdType.sectionTitle,
          ),
          if (statement.trxRef != null)
            Text(paidLine(statement.trxRef!), style: EcomsbdType.caption),
          if (statement.proofUrl != null)
            TextButton(
              onPressed: () => unawaited(openLink(statement.proofUrl!)),
              child: Text(context.tr('money.seeProof')),
            ),
          if (statement.checkUntil != null)
            Text(
              context.tr('money.answerBy', <String, Object?>{
                'date': MaterialLocalizations.of(
                  context,
                ).formatShortDate(statement.checkUntil!.toLocal()),
              }),
            ),
          const SizedBox(height: 8),
          FilledButton(
            onPressed: _busy
                ? null
                : () => unawaited(_run((repo) => repo.received(statement.id))),
            child: Text(context.tr('money.received')),
          ),
          // "Not received" answers a payment the shop marked as sent, with
          // disputes off too.
          if (widget.summary.disputesEnabled ||
              statement.state == 'PAID_MARKED') ...<Widget>[
            TextField(
              controller: _why,
              maxLength: 1000,
              decoration: InputDecoration(
                labelText: context.tr('money.notReceivedWhy'),
                counterText: '',
              ),
            ),
            OutlinedButton(
              onPressed: _busy
                  ? null
                  : () {
                      if (_why.text.trim().length < 3) return;
                      unawaited(
                        _run(
                          (repo) =>
                              repo.notReceived(statement.id, _why.text.trim()),
                        ),
                      );
                    },
              child: Text(context.tr('money.notReceived')),
            ),
          ],
          if (_message != null) Text(_message!, style: EcomsbdType.caption),
        ],
      ),
    );
  }
}
