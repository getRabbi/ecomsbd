import 'package:flutter/material.dart';

import '../../data/market/deals.dart';
import '../../data/market/market_v2.dart';
import '../../data/market/money.dart';
import '../../data/market/withdraw.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../creator_studio/studio_page.dart';
import '../market_v2/mv_ui.dart';

/// The sentence of a state, with its sum or date.
String cardLine(BuildContext context, CreatorBalance balance, String line) {
  final current = balance.current;
  final vars = switch (line) {
    'BELOW_MIN' => <String, Object?>{
      'amount': context.taka(
        (balance.minPaisa - balance.availablePaisa).clamp(0, 1 << 52),
      ),
    },
    'COOLDOWN' => <String, Object?>{
      'date': balance.nextAt == null ? '' : context.fullDate(balance.nextAt!),
    },
    'METHOD_WAIT' => <String, Object?>{
      'date': balance.methodReadyAt == null
          ? ''
          : context.moment(balance.methodReadyAt!),
    },
    'IN_PROGRESS' => <String, Object?>{
      'amount': context.taka(current?.netPaisa ?? balance.pendingPaisa),
      'to':
          methodText(current?.destination, bangla: context.bangla) ??
          context.tr('wd.yourMethod'),
    },
    _ => null,
  };
  return context.mv('wd.line.$line', vars);
}

/// The money card. While ecomsbd holds the money: what can be taken out and the one thing to
/// do about it, in eight states. While shops pay straight: what they owe, and no button that
/// promises a withdrawal.
class MoneyCard extends StatelessWidget {
  const MoneyCard({
    required this.summary,
    required this.now,
    required this.onAct,
    required this.onSeePayments,
    this.earnings,
    this.statements = const <Statement>[],
    super.key,
  });

  final MoneySummary summary;
  final DateTime now;
  final EarningsSummary? earnings;
  final List<Statement> statements;
  final ValueChanged<CardAct> onAct;
  final VoidCallback onSeePayments;

  static const Color _soft = Color(0xFFC7D3E0);

  @override
  Widget build(BuildContext context) => MvPanel(
    key: ValueKey<String>(
      'money-card-${summary.held ? stateOf(summary.balance!, hasMethod: summary.receiveSet) : 'DIRECT'}',
    ),
    color: const Color(0xFF122640),
    gap: 12,
    children: summary.held
        ? _held(context, summary.balance!)
        : _direct(context),
  );

  Widget _sum(BuildContext context, String label, int paisa) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: <Widget>[
      Semantics(
        header: true,
        child: Text(label, style: mvSoft.copyWith(color: _soft)),
      ),
      Text(
        context.taka(paisa),
        key: const ValueKey<String>('money-sum'),
        style: EcomsbdType.screenTitle.copyWith(
          fontSize: 38,
          color: Colors.white,
        ),
      ),
    ],
  );

  List<Widget> _held(BuildContext context, CreatorBalance balance) {
    final view = cardView(balance, hasMethod: summary.receiveSet, now: now);
    final note = mvSoft.copyWith(color: _soft);
    final act = view.act;
    final min = context.taka(balance.minPaisa);
    return <Widget>[
      _sum(context, context.tr('wd.available'), balance.availablePaisa),
      Text(
        cardLine(context, balance, view.line),
        style: mvBody.copyWith(color: Colors.white),
      ),
      if (view.state == 'FAILED' && (balance.current?.note ?? '').isNotEmpty)
        Text(
          context.mv('wd.why', <String, Object?>{'why': balance.current!.note}),
          style: note,
        ),
      if (view.strip case final strip?)
        StepBars(
          of: strip.of,
          done: strip.done,
          color: const Color(0xFF5EEAD4),
          rest: const Color(0xFF3A4D66),
          label: context.mv('wd.strip', <String, Object?>{
            'n': strip.done,
            'of': strip.of,
          }),
        ),
      Text(
        balance.cooldownDays > 0
            ? context.mv('wd.rule', <String, Object?>{
                'min': min,
                'n': balance.cooldownDays,
              })
            : context.mv('wd.ruleMin', <String, Object?>{'min': min}),
        style: note,
      ),
      if (balance.owedPaisa > 0)
        Text(
          context.mv('wd.owed', <String, Object?>{
            'amount': context.taka(balance.owedPaisa),
          }),
          style: note,
        ),
      MvButton(
        context.mv('wd.act.${view.button}', <String, Object?>{'n': view.n}),
        key: const ValueKey<String>('money-act'),
        onPressed: act == null ? null : () => onAct(act),
      ),
      if (view.again)
        MvLink(
          context.tr('wd.act.again'),
          key: const ValueKey<String>('money-again'),
          color: Colors.white,
          onPressed: () => onAct(CardAct.withdraw),
        )
      else if (summary.receiveSet && act != CardAct.method)
        MvLink(
          methodText(summary.receiveMasked, bangla: context.bangla) ??
              context.tr('wd.yourMethod'),
          key: const ValueKey<String>('money-method'),
          color: Colors.white,
          onPressed: () => onAct(CardAct.method),
        ),
    ];
  }

  /// Shops pay the creator themselves: what is due, and from whom next.
  List<Widget> _direct(BuildContext context) {
    final data = earnings;
    final due = data == null
        ? null
        : moneyPipeline(
            data,
            now,
          ).firstWhere((step) => step.step == MoneyStep.due);
    final open =
        statements
            .where((row) => row.state == 'OPEN' || row.state == 'OVERDUE')
            .toList()
          ..sort((a, b) => (a.dueAt ?? now).compareTo(b.dueAt ?? now));
    final late = open.where((row) => row.state == 'OVERDUE').firstOrNull;
    final next = late ?? open.firstOrNull;
    final shop = <String, Object?>{'shop': next?.counterpart};
    final count = due?.count ?? 0;
    return <Widget>[
      _sum(context, context.tr('se.due'), due?.paisa ?? 0),
      Text(
        count > 0
            ? context.mv('se.dueLine', <String, Object?>{'n': count})
            : context.tr('se.dueNone'),
        style: mvBody.copyWith(color: Colors.white),
      ),
      if (next != null &&
          next.counterpart.isNotEmpty &&
          (late != null || next.dueAt != null))
        Text(
          late != null
              ? context.mv('se.dueLate', shop)
              : context.mv('se.dueNext', <String, Object?>{
                  ...shop,
                  'date': context.shortDate(next.dueAt!),
                }),
          style: mvSoft.copyWith(color: _soft),
        ),
      MvButton(
        context.tr('se.seePayments'),
        key: const ValueKey<String>('money-payments'),
        onPressed: onSeePayments,
      ),
    ];
  }
}
