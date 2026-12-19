import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_error.dart';
import '../../core/money.dart';
import '../../data/market/market.dart';
import '../../design/components/navigation.dart';
import '../../design/components/pills.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../../widgets/brand/ecoms_refresh.dart';
import '../hire/ad_placement.dart';
import '../hire/explore_screen.dart';
import '../billing/fee_widgets.dart';
import 'analytics_screen.dart';
import 'discover_creators.dart';
import 'listing_screen.dart';
import 'post_listing_screen.dart';
import 'seller_deals_screens.dart';
import 'seller_feed_screen.dart';

/// Which of the seller's two network tabs this is (network-first P7).
enum CreatorsSection {
  /// D9: finding creators (search, recommended for your deals).
  creators,

  /// D10: your deals, requests from creators, the creators on contract.
  deals,
}

/// The seller's Creators and Deals tabs (V5 spec §5.4, network-first D9/D10).
///
/// Until the shop joins ecomsbd Network (accepts the marketplace terms) both
/// are the Join card; then Creators finds creators and Deals holds the shop's
/// deals and the way to make the next one. Messages and Payments have their
/// own places (the Messages tab, More).
class CreatorsTab extends ConsumerWidget {
  const CreatorsTab({super.key, this.section = CreatorsSection.creators});

  final CreatorsSection section;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final settings = ref.watch(marketSettingsProvider);
    return EcomsRefresh(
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
            title: context.tr(
              section == CreatorsSection.deals
                  ? 'np.dealsTitle'
                  : 'np.creatorsTitle',
            ),
            description: context.tr(
              section == CreatorsSection.deals
                  ? 'np.dealsHint'
                  : 'np.creatorsHint',
            ),
          ),
          const OfferBanner(),
          settings.when(
            data: (value) => !value.joined
                ? _JoinCard(settings: value)
                : section == CreatorsSection.deals
                ? const _Deals()
                : const Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: <Widget>[
                      _FindCreators(),
                      SizedBox(height: EcomsbdSpacing.md),
                      AdPlacementGuide(),
                    ],
                  ),
            loading: () => const Center(child: EcomsLogoLoader(size: 72)),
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

/// D9: search every creator, or start from the ones most likely to sell
/// the shop's live deals.
class _FindCreators extends StatelessWidget {
  const _FindCreators();

  @override
  Widget build(BuildContext context) {
    void push(Widget screen) => unawaited(
      Navigator.of(
        context,
      ).push(MaterialPageRoute<void>(builder: (_) => screen)),
    );
    return ListCard(
      children: <Widget>[
        // M1: Creators opens on the matched feed; A1: Analytics sits beside it.
        ListCardRow(
          key: const ValueKey<String>('creators-feed'),
          icon: Icons.auto_awesome_outlined,
          title: context.tr('sf.title'),
          subtitle: context.tr('sf.subtitle'),
          onTap: () => push(const SellerFeedScreen()),
        ),
        ListCardRow(
          key: const ValueKey<String>('seller-analytics'),
          icon: Icons.insights_outlined,
          title: context.tr('an.title'),
          subtitle: context.tr('an.homeCard'),
          onTap: () => push(const SellerAnalyticsScreen()),
        ),
        ListCardRow(
          key: const ValueKey<String>('creators-explore'),
          icon: Icons.travel_explore_outlined,
          title: context.tr('hire.ex.link'),
          onTap: () => push(const ExploreScreen()),
        ),
        ListCardRow(
          key: const ValueKey<String>('creators-discover'),
          icon: Icons.person_search_outlined,
          title: context.tr('disc.seller.discover'),
          onTap: () => push(const DiscoverCreatorsScreen()),
        ),
      ],
    );
  }
}

class _Deals extends ConsumerWidget {
  const _Deals();

  Future<void> _new(BuildContext context, WidgetRef ref) async {
    await Navigator.of(
      context,
    ).push(MaterialPageRoute<void>(builder: (_) => const PostListingScreen()));
    ref.invalidate(marketListingsProvider);
  }

  Future<void> _push(BuildContext context, Widget screen) => Navigator.of(
    context,
  ).push(MaterialPageRoute<void>(builder: (_) => screen));

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final listings = ref.watch(marketListingsProvider);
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
                    ListCardRow(
                      icon: Icons.inbox_outlined,
                      title: context.tr('deal.seller.requests'),
                      onTap: () => unawaited(
                        _push(context, const SellerRequestsScreen()),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: EcomsbdSpacing.md),
                GroupTitle(context.tr('mkt.deals.title')),
                ListCard(
                  children: <Widget>[
                    for (final item in items)
                      ListCardRow(
                        key: ValueKey<String>('listing-${item.id}'),
                        icon: MarketDestination.creators.icon,
                        title: item.titleEn,
                        // Listings L8: each deal opens its listing page.
                        onTap: () => unawaited(
                          _push(context, ListingScreen(listingId: item.id)),
                        ),
                        subtitle:
                            '${context.tr('mkt.status.${item.status}')} · '
                            '${context.tr('mkt.deals.perDelivered', <String, Object?>{'amount': Money(item.perDeliveredPaisa).format()})}',
                      ),
                  ],
                ),
              ],
            ),
      loading: () => const Center(child: EcomsLogoLoader(size: 72)),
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
