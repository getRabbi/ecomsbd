import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../core/money.dart';
import '../../data/market/deals.dart';
import '../../data/market/money.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../market_money/creator_payments.dart';
import '../market_money/dispute_sheet.dart';

/// The creator's Earnings tab (V5 §5.3.7, WP-M3.5): every amount says its
/// state (estimate, pending, on hold until a date, due from the seller, paid),
/// a countdown to the next releases, six months as bars (a CustomPainter, ADR
/// 0002), the orders that count (no customer details, §3.13) and a claim form.
/// A sale delivered in the last day gets a small celebration (§5.1.4).
/// WP-M4.5: where the creator receives money, the sellers' weekly statements
/// (Received / Not received) and a dispute on each order's commission.
class EarningsView extends ConsumerWidget {
  const EarningsView({super.key});

  static const _buckets = <String>[
    'tracked',
    'pending',
    'on_hold',
    'due',
    'paid',
  ];

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final summary = ref.watch(earningsSummaryProvider);
    final orders =
        ref.watch(attributedOrdersProvider).asData?.value ??
        const <AttributedOrder>[];
    final disputes =
        ref.watch(moneySummaryProvider).asData?.value.disputesEnabled ?? false;
    return summary.when(
      data: (data) {
        final fresh = orders.where(
          (o) =>
              o.state == 'EARNED' &&
              o.holdUntil != null &&
              daysUntil(o.holdUntil) >= 6,
        );
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            if (fresh.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(bottom: EcomsbdSpacing.md),
                child: GlassCard(
                  child: Text(
                    context.tr('earn.celebrate', <String, Object?>{
                      'amount': Money(fresh.first.netPaisa).format(),
                    }),
                    style: EcomsbdType.sectionTitle.copyWith(
                      color: EcomsbdColors.green,
                    ),
                  ),
                ),
              ),
            Wrap(
              spacing: EcomsbdSpacing.sm,
              runSpacing: EcomsbdSpacing.sm,
              children: <Widget>[
                for (final name in _buckets)
                  SizedBox(
                    width:
                        (MediaQuery.sizeOf(context).width -
                            EcomsbdSpacing.page * 2 -
                            EcomsbdSpacing.sm) /
                        2,
                    child: GlassCard(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Text(
                            context.tr('earn.bucket.$name'),
                            style: EcomsbdType.caption,
                          ),
                          const SizedBox(height: 4),
                          Text(
                            Money(data.amountOf(name)).format(),
                            style: EcomsbdType.sectionTitle,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                          ),
                          if (name == 'tracked' || name == 'pending')
                            Text(
                              context.tr('earn.estimate'),
                              style: EcomsbdType.caption.copyWith(
                                color: EcomsbdColors.muted,
                              ),
                            ),
                          if (name == 'paid' && data.hiresPaid.count > 0)
                            Text(
                              context.tr('earn.hires', <String, Object?>{
                                'n': data.hiresPaid.count,
                              }),
                              style: EcomsbdType.caption.copyWith(
                                color: EcomsbdColors.muted,
                              ),
                            ),
                        ],
                      ),
                    ),
                  ),
              ],
            ),
            if (data.openClawbacksPaisa > 0)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text(
                  context.tr('earn.clawbacks', <String, Object?>{
                    'amount': Money(data.openClawbacksPaisa).format(),
                  }),
                  style: EcomsbdType.caption,
                ),
              ),
            if (data.nextReleases.isNotEmpty) ...<Widget>[
              GroupTitle(context.tr('earn.nextReleases')),
              ListCard(
                children: <Widget>[
                  for (final (at, amount) in data.nextReleases.take(5))
                    ListCardRow(
                      icon: Icons.hourglass_bottom_rounded,
                      title: Money(amount).format(),
                      subtitle: context.tr('earn.releaseIn', <String, Object?>{
                        'n': daysUntil(at),
                      }),
                    ),
                ],
              ),
            ],
            GroupTitle(context.tr('earn.monthly')),
            GlassCard(
              child: Semantics(
                label: context.tr('earn.monthly'),
                value: [
                  for (final (month, paisa) in data.months)
                    '$month ${Money(paisa).format()}',
                ].join(', '),
                child: SizedBox(
                  height: 140,
                  child: CustomPaint(
                    painter: MonthlyBarsPainter(
                      months: data.months,
                      bar: EcomsbdColors.orange,
                      baseline: EcomsbdColors.muted2,
                      label: EcomsbdColors.muted,
                    ),
                    size: Size.infinite,
                  ),
                ),
              ),
            ),
            GroupTitle(context.tr('earn.orders')),
            if (orders.isEmpty)
              GlassCard(
                child: EmptyState(
                  icon: Icons.receipt_long_outlined,
                  title: context.tr('earn.ordersEmpty'),
                  message: context.tr('mkt.studio.earnings'),
                ),
              )
            else
              ListCard(
                children: <Widget>[
                  for (final order in orders.take(30))
                    ListCardRow(
                      icon: Icons.receipt_long_outlined,
                      title:
                          '${order.orderNumber} · ${context.tr('earn.state.${order.state}')}',
                      subtitle: <String>[
                        Money(order.netPaisa).format() +
                            (order.estimate
                                ? ' (${context.tr('earn.estimate')})'
                                : ''),
                        if (order.state == 'EARNED')
                          context.tr('earn.releaseIn', <String, Object?>{
                            'n': daysUntil(order.holdUntil),
                          }),
                        if (order.district != null) order.district!,
                        order.items.join(', '),
                      ].join(' · '),
                      // WP-M4.5: a dispute entry point on every money row.
                      onTap: disputes && order.commissionId != null
                          ? () => unawaited(
                              showDisputeSheet(
                                context,
                                commissionId: order.commissionId,
                              ),
                            )
                          : null,
                    ),
                ],
              ),
            const SizedBox(height: EcomsbdSpacing.md),
            const CreatorPaymentsSection(),
            const SizedBox(height: EcomsbdSpacing.md),
            const _ClaimForm(),
          ],
        );
      },
      loading: () => const Center(child: EcomsLogoLoader(size: 72)),
      error: (_, _) => GlassCard(
        child: EmptyState(
          icon: Icons.payments_outlined,
          title: context.tr('mkt.loadFailed'),
          message: context.tr('mkt.studio.earnings'),
          actionLabel: context.tr('common.retry'),
          onAction: () => ref
            ..invalidate(earningsSummaryProvider)
            ..invalidate(attributedOrdersProvider),
        ),
      ),
    );
  }
}

/// Six months of delivered earnings: one series (no legend), thin bars with a
/// rounded data-end on the baseline, the current month labelled.
class MonthlyBarsPainter extends CustomPainter {
  MonthlyBarsPainter({
    required this.months,
    required this.bar,
    required this.baseline,
    required this.label,
  });

  final List<(String, int)> months;
  final Color bar;
  final Color baseline;
  final Color label;

  @override
  void paint(Canvas canvas, Size size) {
    if (months.isEmpty || size.width <= 0) return;
    const bottom = 20.0;
    final base = size.height - bottom;
    final slot = size.width / months.length;
    final width = math.min(24.0, slot * 0.5);
    final peak = math.max(1, months.map((m) => m.$2).reduce(math.max));
    canvas.drawLine(
      Offset(0, base),
      Offset(size.width, base),
      Paint()
        ..color = baseline
        ..strokeWidth = 1,
    );
    final fill = Paint()..color = bar;
    for (var i = 0; i < months.length; i++) {
      final (month, paisa) = months[i];
      final height = (base - 16) * paisa / peak;
      final left = i * slot + (slot - width) / 2;
      if (height > 0) {
        canvas.drawRRect(
          RRect.fromRectAndCorners(
            Rect.fromLTWH(left, base - height, width, height),
            topLeft: Radius.circular(math.min(4, height / 2)),
            topRight: Radius.circular(math.min(4, height / 2)),
          ),
          fill,
        );
      }
      final text = TextPainter(
        text: TextSpan(
          text: month.substring(5),
          style: TextStyle(fontSize: 10, color: label),
        ),
        textDirection: TextDirection.ltr,
      )..layout();
      text.paint(canvas, Offset(left + width / 2 - text.width / 2, base + 4));
    }
  }

  @override
  bool shouldRepaint(MonthlyBarsPainter old) =>
      old.months != months || old.bar != bar;
}

class _ClaimForm extends ConsumerStatefulWidget {
  const _ClaimForm();

  @override
  ConsumerState<_ClaimForm> createState() => _ClaimFormState();
}

class _ClaimFormState extends ConsumerState<_ClaimForm> {
  final _number = TextEditingController();
  String? _contract;
  String? _message;
  bool _busy = false;

  @override
  void dispose() {
    _number.dispose();
    super.dispose();
  }

  Future<void> _send(List<Contract> contracts) async {
    final contract =
        _contract ?? (contracts.isEmpty ? null : contracts.first.id);
    if (contract == null || _number.text.trim().length < 3) return;
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      await ref
          .read(earningsRepositoryProvider)
          .claim(contractId: contract, orderNumber: _number.text.trim());
      _number.clear();
      if (mounted) setState(() => _message = context.tr('earn.claim.sent'));
    } on ApiError catch (error) {
      if (mounted) setState(() => _message = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final contracts =
        ref.watch(contractsProvider).asData?.value ?? const <Contract>[];
    if (contracts.isEmpty) return const SizedBox.shrink();
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(context.tr('earn.claim.title'), style: EcomsbdType.sectionTitle),
          Text(context.tr('earn.claim.hint'), style: EcomsbdType.caption),
          DropdownButton<String>(
            isExpanded: true,
            value: _contract ?? contracts.first.id,
            items: <DropdownMenuItem<String>>[
              for (final contract in contracts)
                DropdownMenuItem<String>(
                  value: contract.id,
                  child: Text(
                    '${contract.title(bangla: false)} · ${contract.counterpart.name}',
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
            ],
            onChanged: (value) => setState(() => _contract = value),
          ),
          TextField(
            controller: _number,
            maxLength: 40,
            decoration: InputDecoration(
              labelText: context.tr('earn.claim.number'),
              counterText: '',
            ),
          ),
          if (_message != null) Text(_message!, style: EcomsbdType.caption),
          const SizedBox(height: 6),
          FilledButton(
            onPressed: _busy ? null : () => unawaited(_send(contracts)),
            child: Text(context.tr('earn.claim.send')),
          ),
        ],
      ),
    );
  }
}
