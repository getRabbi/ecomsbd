import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/money.dart';
import '../../data/billing/billing_providers.dart';
import '../../data/billing/models.dart';
import '../../data/market/market_v2.dart' show inDigits;
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../tokens.dart';
import 'badges.dart';

/// What the creator gets, the ecomsbd fee, the offer and what the seller pays (fees
/// program P6). Every figure comes from the server; this only writes the lines.
class FeeBreakdown extends ConsumerWidget {
  const FeeBreakdown({
    required this.view,
    super.key,
    this.held = false,
    this.children = const <Widget>[],
  });

  final FeeView view;

  /// The discount waits for an admin: the deal paid the normal fee for now.
  final bool held;

  /// Under the lines: the offer that waits for a phone, the code field.
  final List<Widget> children;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final bangla = context.strings.locale == AppLocale.bn;
    final bps = view.feeBps;
    final payout =
        ref.watch(publicPricingProvider).valueOrNull?.payoutFeeBps ?? 0;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        _Line(context.tr('fee.creatorGets'), view.creatorPaisa, id: 'creator'),
        _Line(
          bps == null
              ? context.tr('fee.fee')
              : context.tr('fee.feeRate', <String, Object?>{
                  'rate': percentOfBps(bps),
                }),
          view.grossPaisa,
          id: 'fee',
        ),
        if (view.discountPaisa > 0)
          _Line(
            view.offer?.name(bangla: bangla) ?? context.tr('fee.offer'),
            -view.discountPaisa,
            id: 'offer',
            color: Tone.good.ink,
          ),
        const Divider(height: EcomsbdSpacing.md),
        _Line(
          context.tr('fee.youPay'),
          view.totalPaisa,
          id: 'total',
          strong: true,
        ),
        if (held)
          Padding(
            padding: const EdgeInsets.only(top: EcomsbdSpacing.xs),
            child: Text(
              context.tr('fee.review'),
              key: const ValueKey<String>('fee-review'),
              style: EcomsbdType.caption.copyWith(color: Tone.warning.ink),
            ),
          ),
        const SizedBox(height: EcomsbdSpacing.xs),
        Text(
          payout > 0
              ? context.tr('fee.creatorsFreePayout', <String, Object?>{
                  'payout': inDigits(percentOfBps(payout), bangla: bangla),
                })
              : context.tr('fee.creatorsFree'),
          style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
        ),
        ...children,
      ],
    );
  }
}

class _Line extends StatelessWidget {
  const _Line(
    this.label,
    this.paisa, {
    required this.id,
    this.strong = false,
    this.color,
  });

  final String label;
  final int paisa;
  final String id;
  final bool strong;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final style = strong ? EcomsbdType.bodyStrong : EcomsbdType.body;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Expanded(child: Text(label, style: style)),
          const SizedBox(width: EcomsbdSpacing.sm),
          Text(
            Money(paisa).format(),
            key: ValueKey<String>('fee-$id'),
            style: EcomsbdType.bodyStrong.copyWith(color: color),
          ),
        ],
      ),
    );
  }
}
