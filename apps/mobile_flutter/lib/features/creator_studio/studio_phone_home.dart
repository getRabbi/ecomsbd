import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/money.dart';
import '../../data/hire/work.dart';
import '../../data/market/deals.dart';
import '../../data/market/market.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../market_trust/trust_views.dart';

/// The creator's Home on the phone (network-first P7, `StudioPhone.dc.html`):
/// "Hi, {name}" and the promise, the earnings pipeline (on hold, due this
/// week, paid so far), two live deals with "See all deals", and the paid
/// briefs early-access note while paid work is not open.
class StudioPhoneHome extends ConsumerWidget {
  const StudioPhoneHome({required this.onNavigate, super.key});

  final ValueChanged<String> onNavigate;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final name = ref.watch(creatorProfileProvider).asData?.value.displayName;
    final hire = ref.watch(creatorHireProvider);
    return Column(
      key: const ValueKey<String>('studio-phone-home'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Text(
          context.tr('nst.hi', <String, Object?>{
            'name': (name == null || name.trim().isEmpty) ? '👋' : name.trim(),
          }),
          style: EcomsbdType.pageTitle,
        ),
        const SizedBox(height: EcomsbdSpacing.xs),
        Text(context.tr('nst.promise'), style: EcomsbdType.body),
        const SizedBox(height: EcomsbdSpacing.md),
        const ReviewsToWriteRow(),
        _EarningsCard(onDetails: () => onNavigate('earnings')),
        _DealsForYou(onSeeAll: () => onNavigate('opportunities')),
        if (!hire)
          GlassCard(
            key: const ValueKey<String>('studio-early'),
            margin: const EdgeInsets.only(bottom: EcomsbdSpacing.md),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(context.tr('nst.early'), style: EcomsbdType.eyebrow),
                const SizedBox(height: EcomsbdSpacing.xs),
                Text(context.tr('nst.earlyBody'), style: EcomsbdType.body),
              ],
            ),
          ),
      ],
    );
  }
}

class _EarningsCard extends ConsumerWidget {
  const _EarningsCard({required this.onDetails});

  final VoidCallback onDetails;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final summary = ref.watch(earningsSummaryProvider).asData?.value;
    int sum(List<String> keys) => keys.fold<int>(
      0,
      (total, key) => total + (summary?.amountOf(key) ?? 0),
    );
    final rows = <(String, int)>[
      ('nst.hold', sum(const <String>['on_hold'])),
      ('nst.due', sum(const <String>['due', 'available'])),
      ('nst.paid', sum(const <String>['paid'])),
    ];
    return GlassCard(
      key: const ValueKey<String>('studio-earnings'),
      margin: const EdgeInsets.only(bottom: EcomsbdSpacing.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Row(
            children: <Widget>[
              Expanded(
                child: Text(
                  context.tr('nst.earnings'),
                  style: EcomsbdType.sectionTitle,
                ),
              ),
              TextButton(
                onPressed: onDetails,
                child: Text(context.tr('nst.details')),
              ),
            ],
          ),
          for (final (key, paisa) in rows)
            Padding(
              padding: const EdgeInsets.only(top: EcomsbdSpacing.xs),
              child: Text.rich(
                TextSpan(
                  children: <InlineSpan>[
                    TextSpan(
                      text: Money(paisa).format(),
                      style: EcomsbdType.bodyStrong,
                    ),
                    TextSpan(text: ' ${context.tr(key)}'),
                  ],
                ),
                style: EcomsbdType.body,
              ),
            ),
        ],
      ),
    );
  }
}

class _DealsForYou extends ConsumerWidget {
  const _DealsForYou({required this.onSeeAll});

  final VoidCallback onSeeAll;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final feed = ref.watch(dealFeedProvider(null));
    final bangla = Localizations.localeOf(context).languageCode == 'bn';
    final deals = feed.asData?.value.take(2).toList() ?? const <FeedDeal>[];
    return Padding(
      padding: const EdgeInsets.only(bottom: EcomsbdSpacing.md),
      child: Column(
        key: const ValueKey<String>('studio-deals-for-you'),
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          GroupTitle(context.tr('nst.deals')),
          if (feed.isLoading && deals.isEmpty)
            const Padding(
              padding: EdgeInsets.all(EcomsbdSpacing.md),
              child: Center(child: EcomsLogoLoader(size: 72)),
            )
          else if (deals.isEmpty)
            GlassCard(child: Text(context.tr('nst.noDeals')))
          else
            ListCard(
              children: <Widget>[
                for (final deal in deals)
                  ListCardRow(
                    icon: Icons.local_offer_outlined,
                    title: bangla && (deal.titleBn?.isNotEmpty ?? false)
                        ? deal.titleBn!
                        : deal.titleEn,
                    subtitle:
                        '${deal.sellerName} · '
                        '${context.tr('nst.perDelivered', <String, Object?>{'amount': Money(deal.perDeliveredPaisa).format()})}',
                    onTap: onSeeAll,
                  ),
                ListCardRow(
                  key: const ValueKey<String>('studio-see-all'),
                  icon: Icons.arrow_forward_rounded,
                  title: context.tr('nst.seeAll'),
                  onTap: onSeeAll,
                ),
              ],
            ),
        ],
      ),
    );
  }
}
