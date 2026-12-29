import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../core/money.dart';
import '../../data/billing/models.dart' show percentOfBps;
import '../../data/market/money.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../market_v2/mv_ui.dart' show MvText;
import 'statement_tile.dart';

/// The creator's side of DIRECT settlement in the Earnings tab (V5 §5.3.7,
/// WP-M4.5): where they receive money (asked at the first earning) and the
/// sellers' weekly statements with **Received** / **Not received** (a
/// NON_PAYMENT dispute). Hidden while the money side cannot load.
class CreatorPaymentsSection extends ConsumerWidget {
  const CreatorPaymentsSection({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final summary = ref.watch(moneySummaryProvider).asData?.value;
    if (summary == null) return const SizedBox.shrink();
    final statements =
        ref.watch(statementsProvider).asData?.value ?? const <Statement>[];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        if (summary.mode == 'ESCROW')
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(
                  context.tr('money.balance.available', <String, Object?>{
                    'amount': context.taka(summary.availablePaisa),
                  }),
                  style: EcomsbdType.sectionTitle,
                ),
                if (summary.payoutFeeBps > 0) ...<Widget>[
                  const SizedBox(height: EcomsbdSpacing.xs),
                  Text(
                    context.tr('money.balance.fee', <String, Object?>{
                      'rate': context.digits(
                        percentOfBps(summary.payoutFeeBps),
                      ),
                    }),
                    style: EcomsbdType.caption,
                  ),
                  Text(
                    context.tr('money.balance.net', <String, Object?>{
                      'amount': context.taka(
                        summary.availablePaisa - summary.payoutFeePaisa,
                      ),
                    }),
                    style: EcomsbdType.bodyStrong,
                  ),
                ],
              ],
            ),
          ),
        const SizedBox(height: EcomsbdSpacing.md),
        _ReceiveCard(summary: summary),
        GroupTitle(context.tr('money.creator.statements')),
        if (statements.isEmpty)
          GlassCard(
            child: EmptyState(
              icon: Icons.receipt_long_outlined,
              title: context.tr('money.creator.statementsEmpty'),
              message: context.tr('money.receive.hint'),
            ),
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
          const SizedBox(height: 8),
          FilledButton(
            onPressed: _busy
                ? null
                : () => unawaited(_run((repo) => repo.received(statement.id))),
            child: Text(context.tr('money.received')),
          ),
          if (widget.summary.disputesEnabled) ...<Widget>[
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

class _ReceiveCard extends ConsumerStatefulWidget {
  const _ReceiveCard({required this.summary});

  final MoneySummary summary;

  @override
  ConsumerState<_ReceiveCard> createState() => _ReceiveCardState();
}

class _ReceiveCardState extends ConsumerState<_ReceiveCard> {
  final _number = TextEditingController();
  String _kind = 'BKASH';
  String? _message;
  bool _busy = false;
  bool _editing = false;

  @override
  void dispose() {
    _number.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (_number.text.trim().isEmpty) return;
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      await ref
          .read(moneyRepositoryProvider)
          .setReceiveMethod(_kind, _number.text.trim());
      _number.clear();
      ref.invalidate(moneySummaryProvider);
      if (mounted) setState(() => _editing = false);
    } on ApiError catch (error) {
      if (mounted) setState(() => _message = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final summary = widget.summary;
    final form = _editing || !summary.receiveSet;
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(
            context.tr('money.receive.title'),
            style: EcomsbdType.sectionTitle,
          ),
          Text(
            summary.receiveSet
                ? context.tr('money.receive.current', <String, Object?>{
                    'masked': summary.receiveMasked ?? '',
                  })
                : context.tr('money.receive.missing'),
            style: EcomsbdType.caption,
          ),
          if (form) ...<Widget>[
            DropdownButton<String>(
              isExpanded: true,
              value: _kind,
              items: const <DropdownMenuItem<String>>[
                DropdownMenuItem<String>(value: 'BKASH', child: Text('bKash')),
                DropdownMenuItem<String>(value: 'NAGAD', child: Text('Nagad')),
              ],
              onChanged: (value) => setState(() => _kind = value ?? _kind),
            ),
            TextField(
              controller: _number,
              keyboardType: TextInputType.phone,
              maxLength: 20,
              decoration: InputDecoration(
                labelText: context.tr('money.receive.number'),
                counterText: '',
              ),
            ),
            if (_message != null) Text(_message!, style: EcomsbdType.caption),
            FilledButton(
              onPressed: _busy ? null : () => unawaited(_save()),
              child: Text(context.tr('money.receive.save')),
            ),
          ] else
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton(
                onPressed: () => setState(() => _editing = true),
                child: Text(context.tr('money.receive.save')),
              ),
            ),
          Text(context.tr('money.receive.hint'), style: EcomsbdType.caption),
        ],
      ),
    );
  }
}
