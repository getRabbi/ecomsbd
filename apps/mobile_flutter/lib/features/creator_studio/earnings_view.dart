import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/market/deals.dart';
import '../../data/market/earnings_series.dart';
import '../../data/market/market_v2.dart';
import '../../data/market/money.dart';
import '../../data/market/withdraw.dart' show CardAct;
import '../../l10n/app_strings.dart';
import '../market_money/creator_payments.dart';
import '../market_money/money_card.dart';
import '../market_money/payout_method_screen.dart';
import '../market_money/withdraw_screen.dart';
import '../market_money/withdrawals_view.dart';
import '../market_v2/mv_ui.dart';
import 'earnings_chart.dart';
import 'links_orders.dart';
import 'studio_page.dart';
import 'verify_screen.dart';

enum EarningsTab { overview, withdrawals, statements, links }

/// The creator's Earnings (Creator Studio final, `PhoneEarnings`): the summary, the
/// withdrawals (while ecomsbd holds the money) or the shops' statements (while they pay
/// straight), then links and orders. Every sum is the API's.
class EarningsView extends ConsumerStatefulWidget {
  const EarningsView({super.key, this.onNavigate, this.first});

  /// Opens another tab of the Studio by name.
  final ValueChanged<String>? onNavigate;

  /// Where a notice leads.
  final EarningsTab? first;

  @override
  ConsumerState<EarningsView> createState() => _EarningsViewState();
}

class _EarningsViewState extends ConsumerState<EarningsView> {
  late EarningsTab _tab = widget.first ?? EarningsTab.overview;

  Future<void> _act(CardAct act) async {
    switch (act) {
      case CardAct.follow:
        setState(() => _tab = EarningsTab.withdrawals);
      case CardAct.withdraw:
        final follow = await openStudio<bool>(context, const WithdrawScreen());
        if (mounted && (follow ?? false)) {
          setState(() => _tab = EarningsTab.withdrawals);
        }
      case CardAct.method:
        await openStudio<void>(context, const PayoutMethodScreen());
        ref.invalidate(moneySummaryProvider);
      case CardAct.verify:
        await openStudio<void>(context, const VerifyScreen());
    }
  }

  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(moneySummaryProvider);
    final money = answer.valueOrNull;
    final held = money?.held ?? false;
    final tabs = <EarningsTab>[
      EarningsTab.overview,
      if (held) EarningsTab.withdrawals,
      EarningsTab.statements,
      EarningsTab.links,
    ];
    final tab = tabs.contains(_tab) ? _tab : EarningsTab.overview;
    return MvSideScope(
      side: MvSide.creator,
      child: MvColumn(
        children: <Widget>[
          MvRail(
            gap: 8,
            children: <Widget>[
              for (final item in tabs)
                MvChip(
                  context.tr('se.tab.${item.name}'),
                  key: ValueKey<String>('earnings-${item.name}'),
                  on: item == tab,
                  onTap: () => setState(() => _tab = item),
                ),
            ],
          ),
          if (money == null)
            answer.hasError
                ? MvError(
                    answer.error!,
                    onRetry: () => ref.invalidate(moneySummaryProvider),
                  )
                : const MvWait(height: 230)
          else
            switch (tab) {
              EarningsTab.overview => _Overview(
                money: money,
                onAct: (act) => unawaited(_act(act)),
                onSeePayments: () =>
                    setState(() => _tab = EarningsTab.statements),
              ),
              EarningsTab.withdrawals => WithdrawalsView(
                summary: money,
                onMethod: () => unawaited(_act(CardAct.method)),
              ),
              EarningsTab.statements => const CreatorPaymentsSection(),
              EarningsTab.links => LinksOrdersView(
                onFindWork: () => widget.onNavigate?.call('opportunities'),
              ),
            },
        ],
      ),
    );
  }
}

class _Overview extends ConsumerWidget {
  const _Overview({
    required this.money,
    required this.onAct,
    required this.onSeePayments,
  });

  final MoneySummary money;
  final ValueChanged<CardAct> onAct;
  final VoidCallback onSeePayments;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final answer = ref.watch(earningsSummaryProvider);
    final data = answer.valueOrNull;
    // Only the card of a creator who is paid straight reads the shops' statements.
    final statements = money.held
        ? const <Statement>[]
        : ref.watch(statementsProvider).valueOrNull ?? const <Statement>[];
    final now = DateTime.now();
    return MvColumn(
      children: <Widget>[
        MoneyCard(
          summary: money,
          earnings: data,
          statements: statements,
          now: now,
          onAct: onAct,
          onSeePayments: onSeePayments,
        ),
        if (data != null)
          _Steps(data: data, now: now)
        else if (answer.hasError)
          MvError(
            answer.error!,
            onRetry: () => ref.invalidate(earningsSummaryProvider),
          )
        else
          const MvWait(height: 90),
        if (data != null && data.openClawbacksPaisa > 0 && !money.held)
          Text(
            context.mv('earn.clawbacks', <String, Object?>{
              'amount': context.taka(data.openClawbacksPaisa),
            }),
            style: mvSoft,
          ),
        const PerformanceCard(),
        if (data != null) _Next(data: data, held: money.held),
      ],
    );
  }
}

/// On the way and on hold, side by side; what was received under them once there is some.
class _Steps extends StatelessWidget {
  const _Steps({required this.data, required this.now});

  final EarningsSummary data;
  final DateTime now;

  @override
  Widget build(BuildContext context) {
    final steps = moneyPipeline(data, now);
    PipelineStep of(MoneyStep step) =>
        steps.firstWhere((item) => item.step == step);
    final (way, hold, paid) = (
      of(MoneyStep.way),
      of(MoneyStep.hold),
      of(MoneyStep.paid),
    );
    MvBox box(PipelineStep step, String name, String count, {String? more}) =>
        MvBox(
          key: ValueKey<String>('step-${step.step.name}'),
          color: Colors.white,
          value: context.taka(step.paisa),
          label: context.tr(name),
          note: <String>[
            if (step.count > 0)
              context.mv(count, <String, Object?>{'n': step.count}),
            ?more,
          ].join(' · '),
        );
    return MvColumn(
      gap: 8,
      children: <Widget>[
        MvEqualRow(
          children: <Widget>[
            box(way, 'se.way', 'se.wayCount'),
            box(hold, 'se.hold', 'se.holdCount'),
          ],
        ),
        if (paid.hasMoney)
          box(
            paid,
            'se.paid',
            'se.paidCount',
            more: paid.hires > 0
                ? context.mv('earn.hires', <String, Object?>{'n': paid.hires})
                : null,
          ),
      ],
    );
  }
}

class _Next extends StatelessWidget {
  const _Next({required this.data, required this.held});

  final EarningsSummary data;
  final bool held;

  @override
  Widget build(BuildContext context) {
    final days = releaseDays(data.nextReleases);
    return MvPanel(
      key: const ValueKey<String>('earnings-next'),
      gap: 6,
      children: <Widget>[
        MvHead(context.tr(held ? 'se.next' : 'se.nextDirect')),
        if (days.isEmpty)
          Text(context.tr('se.nextNone'), style: mvSoft)
        else
          StudioRows(
            children: <Widget>[
              for (final day in days.take(5))
                Row(
                  children: <Widget>[
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Text(context.fullDate(day.at), style: mvStrong),
                          Text(
                            context.mv('se.nextOrders', <String, Object?>{
                              'n': day.count,
                            }),
                            style: mvSoft,
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(width: 10),
                    Text(context.taka(day.paisa), style: mvPrice),
                  ],
                ),
            ],
          ),
      ],
    );
  }
}
