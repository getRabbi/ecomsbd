import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/money.dart';
import '../../data/market/deals.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../market_money/dispute_sheet.dart';

/// V5 WP-M3.5: on an order's detail, the creator it counts for and the
/// commission line (the shop's cost; an estimate until delivery). Nothing at
/// all where the market is off or the order counts for nobody.
class OrderCreatorLine extends ConsumerWidget {
  const OrderCreatorLine({required this.orderId, super.key});

  final String orderId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    // A detail screen pumped without a session (tests) has no auth controller.
    if (!ref.exists(authControllerProvider)) return const SizedBox.shrink();
    final profile = ref.watch(authControllerProvider).profile;
    if (!(profile?.marketAvailable ?? false)) return const SizedBox.shrink();
    final data = ref.watch(orderAttributionProvider(orderId)).asData?.value;
    final attribution = data?['attribution'] as Map<String, dynamic>?;
    if (attribution == null) return const SizedBox.shrink();
    final creator = attribution['creator'] as Map<String, dynamic>? ?? const {};
    final handle = creator['handle'] as String?;
    final rows = (data?['commissions'] as List<dynamic>? ?? const <dynamic>[])
        .cast<Map<String, dynamic>>();
    return Padding(
      padding: const EdgeInsets.only(top: EcomsbdSpacing.sm),
      child: GlassCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(context.tr('earn.order.title'), style: EcomsbdType.caption),
            Text(
              handle == null ? '${creator['name'] ?? ''}' : '@$handle',
              style: EcomsbdType.sectionTitle,
            ),
            for (final row in rows)
              Text(
                '${context.tr('earn.state.${row['state']}')} · '
                '${context.tr(row['estimate'] == true ? 'earn.order.costEstimate' : 'earn.order.cost', <String, Object?>{'amount': Money((row['seller_cost_paisa'] as num?)?.toInt() ?? 0).format()})}',
                style: EcomsbdType.caption,
              ),
            // WP-M4.5: a dispute entry point on the money line.
            if (rows.isNotEmpty && rows.last['state'] != 'VOID')
              TextButton(
                onPressed: () => unawaited(
                  showDisputeSheet(
                    context,
                    commissionId: rows.last['id'] as String?,
                  ),
                ),
                child: Text(context.tr('dispute.open')),
              ),
          ],
        ),
      ),
    );
  }
}
