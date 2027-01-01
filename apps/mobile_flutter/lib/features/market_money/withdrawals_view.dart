import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/billing/models.dart' show percentOfBps;
import '../../data/market/money.dart';
import '../../data/market/withdraw.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../creator_studio/studio_page.dart';
import '../market_v2/mv_ui.dart';
import 'method_parts.dart';
import 'money_card.dart' show cardLine;

/// The withdrawals (`PhoneWithdrawals`): the one on its way, when the next one opens, where
/// they go, and all of them.
class WithdrawalsView extends ConsumerWidget {
  const WithdrawalsView({
    required this.summary,
    required this.onMethod,
    super.key,
  });

  final MoneySummary summary;
  final VoidCallback onMethod;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final answer = ref.watch(railOperationsProvider);
    final all = withdrawalsOf(answer.valueOrNull ?? const <RailOperation>[]);
    final latest = all.where((op) => op.open).firstOrNull ?? all.firstOrNull;
    final balance = summary.balance!;
    return MvColumn(
      children: <Widget>[
        if (answer.hasError && !answer.hasValue)
          MvError(
            answer.error!,
            onRetry: () => ref.invalidate(railOperationsProvider),
          )
        else if (!answer.hasValue)
          const MvWait(height: 300),
        if (latest != null) _Tracker(latest),
        _Next(balance: balance, hasMethod: summary.receiveSet),
        MvPanel(
          children: <Widget>[
            MethodLine(
              masked: summary.receiveSet ? summary.receiveMasked ?? '' : null,
              hint: context.tr(
                summary.receiveSet ? 'wd.methodHint' : 'wd.line.NO_METHOD',
              ),
              onChange: onMethod,
              action: summary.receiveSet
                  ? null
                  : context.tr('wd.act.addMethod'),
            ),
          ],
        ),
        if (answer.hasValue)
          MvPanel(
            key: const ValueKey<String>('withdraw-history'),
            gap: 6,
            children: <Widget>[
              MvHead(context.tr('wd.history')),
              if (all.isEmpty)
                StudioNothing(
                  context.tr('wd.none'),
                  hint: context.tr('wd.noneHint'),
                )
              else
                StudioRows(children: <Widget>[for (final op in all) _Row(op)]),
            ],
          ),
      ],
    );
  }
}

class _Tracker extends StatelessWidget {
  const _Tracker(this.op);

  final RailOperation op;

  @override
  Widget build(BuildContext context) {
    final to =
        methodText(op.destination, bangla: context.bangla) ??
        context.tr('wd.yourMethod');
    final amount = context.taka(op.amountPaisa);
    final under = op.failed
        ? <String>[
            context.tr('wd.noFeeTaken'),
            if ((op.note ?? '').isNotEmpty) op.note!,
          ].join('. ')
        : op.feePaisa > 0
        ? context.mv('wd.less', <String, Object?>{
            'amount': amount,
            'rate': context.digits(percentOfBps(op.feeBps)),
            'fee': context.taka(op.feePaisa),
          })
        : context.mv('wd.noFee', <String, Object?>{'amount': amount});
    return MvPanel(
      key: const ValueKey<String>('withdraw-tracker'),
      children: <Widget>[
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(
              op.open
                  ? context.mv('wd.onWay', <String, Object?>{'to': to})
                  : '${context.tr('wd.state.${op.said}')} · $to',
              style: mvSoft,
            ),
            Text(
              context.taka(op.failed ? op.amountPaisa : op.netPaisa),
              style: EcomsbdType.screenTitle.copyWith(
                fontSize: 30,
                color: EcomsbdColors.ink,
              ),
            ),
            Text(under, style: mvSoft),
          ],
        ),
        TrackList(op: op),
        if (op.trxRef != null)
          SelectableText(
            context.tr('wd.trx', <String, Object?>{'ref': op.trxRef}),
            style: mvSoft,
          ),
      ],
    );
  }
}

class _Next extends StatelessWidget {
  const _Next({required this.balance, required this.hasMethod});

  final CreatorBalance balance;
  final bool hasMethod;

  @override
  Widget build(BuildContext context) {
    final now = DateTime.now();
    final view = cardView(balance, hasMethod: hasMethod, now: now);
    final days = balance.cooldownDays;
    final waits = balance.nextAt != null && balance.nextAt!.isAfter(now)
        ? balance.nextAt
        : null;
    final passed = waits == null
        ? days
        : now
              .difference(waits.subtract(Duration(days: days)))
              .inDays
              .clamp(0, days);
    return MvPanel(
      gap: 10,
      children: <Widget>[
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(context.tr('wd.next'), style: mvSoft),
            Text(
              waits != null
                  ? context.fullDate(waits)
                  : view.act == CardAct.withdraw
                  ? context.tr('wd.nextNow')
                  : cardLine(context, balance, view.line),
              key: const ValueKey<String>('withdraw-next'),
              style: mvTitle,
            ),
          ],
        ),
        if (days > 1 && days <= 14)
          StepBars(
            of: days,
            done: passed,
            label: context.mv('wd.strip', <String, Object?>{
              'n': passed,
              'of': days,
            }),
          ),
        if (days > 0)
          Text(
            context.mv('wd.nextHint', <String, Object?>{'n': days}),
            style: mvSoft,
          ),
      ],
    );
  }
}

class _Row extends StatelessWidget {
  const _Row(this.op);

  final RailOperation op;

  @override
  Widget build(BuildContext context) {
    final got = <String, Object?>{'amount': context.taka(op.netPaisa)};
    final under = op.failed
        ? <String>[
            context.tr('wd.noFeeTaken'),
            if ((op.note ?? '').isNotEmpty) op.note!,
          ].join('. ')
        : <String>[
            context.mv(
              op.status == 'SUCCEEDED' ? 'wd.received' : 'wd.receives',
              got,
            ),
            if (op.trxRef != null)
              context.tr('wd.trx', <String, Object?>{'ref': op.trxRef}),
          ].join(' · ');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Wrap(
          spacing: 10,
          runSpacing: 4,
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: <Widget>[
            Text(
              '${context.shortDate(op.createdAt)} · ${context.taka(op.amountPaisa)}',
              style: mvStrong,
            ),
            StudioPill(
              context.tr('wd.state.${op.said}'),
              tone: switch (op.said) {
                'SUCCEEDED' => PillTone.good,
                'FAILED' => PillTone.bad,
                _ => PillTone.brand,
              },
            ),
          ],
        ),
        const SizedBox(height: 2),
        Text(under, style: mvSoft),
      ],
    );
  }
}
