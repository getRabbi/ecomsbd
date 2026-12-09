import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_error.dart';
import '../../core/money.dart';
import '../../data/hire/explore.dart';
import '../../data/market/market.dart';
import '../../design/components/navigation.dart';
import '../../design/components/pills.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../hire/campaign_screens.dart';
import '../hire/explore_screen.dart';
import '../hire/hire_screens.dart';
import '../market_money/seller_money_screen.dart';
import '../market_trust/trust_views.dart';
import 'discover_creators.dart';
import 'new_deal_screen.dart';
import 'seller_deals_screens.dart';

/// The seller's "Creators" section (V5 spec §5.4).
///
/// Until the shop joins ecomsbd Network (accepts the marketplace terms) this
/// is the Join card; then the shop's deals and the way to make the next one.
class CreatorsTab extends ConsumerWidget {
  const CreatorsTab({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final settings = ref.watch(marketSettingsProvider);
    return RefreshIndicator(
      onRefresh: () async {
        ref
          ..invalidate(marketSettingsProvider)
          ..invalidate(marketListingsProvider);
      },
      child: ListView(
        padding: EdgeInsets.fromLTRB(
          EcomsbdSpacing.page,
          EcomsbdLayout.shellTopPadding(context),
          EcomsbdSpacing.page,
          EcomsbdSpacing.bottomNavClearance,
        ),
        children: <Widget>[
          PageHeader(
            eyebrow: context.tr('mkt.creators.eyebrow'),
            title: context.tr('mkt.creators.title'),
            description: context.tr('mkt.creators.description'),
          ),
          settings.when(
            data: (value) =>
                value.joined ? const _Deals() : _JoinCard(settings: value),
            loading: () => const Center(child: CircularProgressIndicator()),
            error: (_, _) => GlassCard(
              child: EmptyState(
                icon: MarketDestination.creators.icon,
                title: context.tr('mkt.loadFailed'),
                message: context.tr('mkt.creators.soon'),
                actionLabel: context.tr('common.retry'),
                onAction: () => ref.invalidate(marketSettingsProvider),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _JoinCard extends ConsumerStatefulWidget {
  const _JoinCard({required this.settings});

  final MarketSettings settings;

  @override
  ConsumerState<_JoinCard> createState() => _JoinCardState();
}

class _JoinCardState extends ConsumerState<_JoinCard> {
  bool _busy = false;
  String? _error;

  Future<void> _join() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref
          .read(marketRepositoryProvider)
          .join(widget.settings.termsVersion);
      ref.invalidate(marketSettingsProvider);
    } on ApiError catch (error) {
      if (mounted) setState(() => _error = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final owner =
        ref.watch(authControllerProvider).profile?.can('settings.manage') ??
        false;
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(context.tr('mkt.join.title'), style: EcomsbdType.sectionTitle),
          const SizedBox(height: 6),
          Text(context.tr('mkt.join.body'), style: EcomsbdType.body),
          if (_error != null) ...<Widget>[
            const SizedBox(height: 8),
            Text(
              _error!,
              style: EcomsbdType.caption.copyWith(color: EcomsbdColors.red),
            ),
          ],
          const SizedBox(height: EcomsbdSpacing.md),
          if (owner)
            SizedBox(
              width: double.infinity,
              child: FilledButton(
                onPressed: _busy ? null : () => unawaited(_join()),
                child: Text(context.tr('mkt.join.accept')),
              ),
            )
          else
            Text(
              context.tr('mkt.join.ownerOnly'),
              style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
            ),
        ],
      ),
    );
  }
}

class _Deals extends ConsumerWidget {
  const _Deals();

  Future<void> _new(BuildContext context, WidgetRef ref) async {
    await Navigator.of(
      context,
    ).push(MaterialPageRoute<void>(builder: (_) => const NewDealScreen()));
    ref.invalidate(marketListingsProvider);
  }

  Future<void> _push(BuildContext context, Widget screen) => Navigator.of(
    context,
  ).push(MaterialPageRoute<void>(builder: (_) => screen));

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final listings = ref.watch(marketListingsProvider);
    final hire = ref.watch(hireAvailableProvider);
    final explore = ListCardRow(
      icon: Icons.travel_explore_outlined,
      title: context.tr('hire.ex.link'),
      onTap: () => unawaited(_push(context, const ExploreScreen())),
    );
    // V6 WP-H2.5: campaigns with bids, and every hire.
    final hireRows = <Widget>[
      explore,
      ListCardRow(
        key: const ValueKey<String>('creators-campaigns'),
        icon: Icons.campaign_outlined,
        title: context.tr('hire.w.campaigns'),
        onTap: () => unawaited(_push(context, const HireCampaignsScreen())),
      ),
      ListCardRow(
        key: const ValueKey<String>('creators-hires'),
        icon: Icons.work_outline_rounded,
        title: context.tr('hire.w.hires'),
        onTap: () => unawaited(_push(context, const HiresScreen())),
      ),
    ];
    final create = SizedBox(
      width: double.infinity,
      child: FilledButton.icon(
        onPressed: () => unawaited(_new(context, ref)),
        icon: const Icon(Icons.add_rounded),
        label: Text(context.tr('mkt.deals.new')),
      ),
    );
    return listings.when(
      data: (items) => items.isEmpty
          ? Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                GlassCard(
                  child: EmptyState(
                    icon: MarketDestination.creators.icon,
                    title: context.tr('mkt.deals.empty'),
                    message: context.tr('mkt.creators.description'),
                    actionLabel: context.tr('mkt.deals.new'),
                    onAction: () => unawaited(_new(context, ref)),
                  ),
                ),
                // Paid work needs no commission deal first.
                if (hire) ...<Widget>[
                  const SizedBox(height: EcomsbdSpacing.md),
                  ListCard(children: hireRows),
                ],
              ],
            )
          : Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                create,
                const SizedBox(height: EcomsbdSpacing.md),
                // Phase M2: contracts, requests and chat with creators.
                ListCard(
                  children: <Widget>[
                    ListCardRow(
                      icon: Icons.handshake_outlined,
                      title: context.tr('deal.seller.contracts'),
                      onTap: () => unawaited(
                        _push(context, const SellerContractsScreen()),
                      ),
                    ),
                    // Phase M5: creators most likely to sell a live deal.
                    ListCardRow(
                      icon: Icons.person_search_outlined,
                      title: context.tr('disc.seller.discover'),
                      onTap: () => unawaited(
                        _push(context, const DiscoverCreatorsScreen()),
                      ),
                    ),
                    // V6 WP-H1.4: compare creators and prices for paid work.
                    if (hire) ...hireRows,
                    ListCardRow(
                      icon: Icons.inbox_outlined,
                      title: context.tr('deal.seller.requests'),
                      onTap: () => unawaited(
                        _push(context, const SellerRequestsScreen()),
                      ),
                    ),
                    ListCardRow(
                      icon: Icons.forum_outlined,
                      title: context.tr('deal.seller.inbox'),
                      onTap: () =>
                          unawaited(_push(context, const SellerInboxScreen())),
                    ),
                    // Phase M4: weekly statements and fee invoices.
                    ListCardRow(
                      icon: Icons.account_balance_wallet_outlined,
                      title: context.tr('money.title'),
                      onTap: () =>
                          unawaited(_push(context, const SellerMoneyScreen())),
                    ),
                    // WP-M6.1: badges and reviews from creators.
                    ListCardRow(
                      icon: Icons.verified_outlined,
                      title: context.tr('trust.seller.link'),
                      onTap: () =>
                          unawaited(_push(context, const SellerTrustScreen())),
                    ),
                  ],
                ),
                const SizedBox(height: EcomsbdSpacing.md),
                GroupTitle(context.tr('mkt.deals.title')),
                ListCard(
                  children: <Widget>[
                    for (final item in items)
                      ListCardRow(
                        icon: MarketDestination.creators.icon,
                        title: item.titleEn,
                        subtitle:
                            '${context.tr('mkt.status.${item.status}')} · '
                            '${context.tr('mkt.deals.perDelivered', <String, Object?>{'amount': Money(item.perDeliveredPaisa).format()})}',
                      ),
                  ],
                ),
              ],
            ),
      loading: () => const Center(child: CircularProgressIndicator()),
      error: (_, _) => GlassCard(
        child: EmptyState(
          icon: MarketDestination.creators.icon,
          title: context.tr('mkt.loadFailed'),
          message: context.tr('mkt.creators.soon'),
          actionLabel: context.tr('common.retry'),
          onAction: () => ref.invalidate(marketListingsProvider),
        ),
      ),
    );
  }
}

/// [CreatorsTab] pushed from More (`MARKET_SELLER_TAB=MORE`), with a way back.
class CreatorsPage extends StatelessWidget {
  const CreatorsPage({super.key});

  @override
  Widget build(BuildContext context) {
    return EcomsbdScaffold(
      topBar: GlassTopBar(
        leading: GlassBackPill(onPressed: () => Navigator.of(context).pop()),
        actions: const <Widget>[],
      ),
      child: const CreatorsTab(),
    );
  }
}
