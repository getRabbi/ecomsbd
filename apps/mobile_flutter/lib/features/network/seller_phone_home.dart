import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/analytics/analytics_providers.dart';
import '../../data/market/market_v2.dart';
import '../../data/market/market_v2_api.dart';
import '../../data/network/features.dart';
import '../../data/network/network_access.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_refresh.dart';
import '../billing/fee_widgets.dart';
import '../billing/plans_card.dart';
import '../market_seller/post_listing_screen.dart';
import '../market_v2/match_deck.dart';
import '../market_v2/mv_ui.dart';
import '../market_v2/seller_home.dart';
import '../market_v2/today.dart';
import 'network_widgets.dart';

/// The seller's Home on the phone (Marketplace V2): the greeting with the first thing that
/// waits, Today, the five of the day, the shop's jobs, the creators that fit, what creators
/// brought, the videos that sold, the budget, the listings, the Workstation and the invite
/// link. Every number is real; a block without data is not drawn. A block is built, and
/// read, only when it comes near the screen (D13): the list is lazy.
class SellerPhoneHome extends ConsumerWidget {
  const SellerPhoneHome({required this.onNavigate, super.key});

  final ValueChanged<String> onNavigate;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final profile = ref.watch(authControllerProvider).profile;
    final shop = profile?.activeTenant?.name ?? '';
    // Browsing needs no verification; the matched side does.
    final (:browse, deals: open) = shopAccess(profile);
    final counts = open ? ref.watch(sellerCountsProvider).valueOrNull : null;
    final reading = browse ? ref.watch(todayProvider) : null;
    final today = reading?.valueOrNull;
    int number(String key) => (counts?[key] as num?)?.toInt() ?? 0;
    // A shop that has not worked with anybody yet: no rows of zeros.
    final fresh =
        !open ||
        (counts != null &&
            number('contracts') == 0 &&
            number('hires') == 0 &&
            counts['listings'] == 0);
    final matches = today?.matches;
    final creators = <CreatorModel>[
      for (final match in matches?.creators ?? const <CreatorMatch>[])
        match.creator,
    ];
    final sold = today?.sold ?? const <SoldVideo>[];
    void seeCreators() => onNavigate('creators');

    return EcomsRefresh(
      onRefresh: () async {
        ref
          ..invalidate(todayProvider)
          ..invalidate(sellerCountsProvider)
          ..invalidate(sellerHomeFeedProvider)
          ..invalidate(sellerOverviewProvider)
          ..invalidate(statementsDueProvider)
          ..invalidate(myListingsProvider)
          ..invalidate(networkAccessProvider)
          ..invalidate(homeMetricsProvider);
      },
      child: ListView(
        key: const ValueKey<String>('seller-phone-home'),
        padding: EdgeInsets.fromLTRB(
          mvPage,
          EcomsbdLayout.shellTopPadding(context),
          mvPage,
          EcomsbdSpacing.bottomNavClearance,
        ),
        children: <Widget>[
          _Greeting(
            shop: shop,
            first: counts == null ? null : sellerNeeds(counts).firstOrNull,
            fresh: fresh,
            onNavigate: onNavigate,
          ),
          const SizedBox(height: mvGap),
          if (open)
            MvButtonRow(
              children: <Widget>[
                MvButton(
                  context.mv('mv.x.post'),
                  key: const ValueKey<String>('home-post-deal'),
                  onPressed: opens(context, () => const PostListingScreen()),
                ),
                MvButton.main(
                  context.tr('np.inviteCreators'),
                  key: const ValueKey<String>('home-invite'),
                  onPressed: seeCreators,
                ),
              ],
            ),
          const SizedBox(height: mvGap),
          const RequestAccessCard(),
          // The place of Today and the matches: nothing below them reads before they came.
          if (reading != null && reading.isLoading && today == null)
            MvBlock(const MvWait(height: 880)),
          if (today != null)
            MvBlock(SellerToday(answer: today, title: context.mv('mv.today'))),
          if (matches != null && matches.creators.isNotEmpty)
            MvBlock(
              MatchDeck(
                matches,
                key: ValueKey<String>('matches-${matches.nextAt}'),
              ),
            ),
          if (!fresh) MvBlock(ShopToday(onNavigate: onNavigate)),
          if (browse)
            MvBlock(
              CreatorsForYou(
                matched: open,
                matches: creators,
                onSeeAll: seeCreators,
              ),
            ),
          if (!fresh) MvBlock(const BroughtYou()),
          if (sold.isNotEmpty) MvBlock(SoldVideos(sold)),
          if (browse) MvBlock(const BudgetFinder()),
          if (!fresh)
            MvBlock(YourListings(onSeeAll: () => onNavigate('deals'))),
          if (browse)
            MvBlock(
              MoreCreators(
                shown: creators,
                matched: open,
                onSeeAll: seeCreators,
              ),
            ),
          if ((profile?.workstationUsed ?? false) &&
              (profile?.can('money.view') ?? false))
            MvBlock(WorkstationToday(onOpen: () => onNavigate('workstation'))),
          if (open) MvBlock(KnowCreator(shop: shop)),
          const OfferBanner(),
          const FeeChangeBanner(),
        ],
      ),
    );
  }
}

/// "Good afternoon, {shop}" and the one thing to do first.
class _Greeting extends StatelessWidget {
  const _Greeting({
    required this.shop,
    required this.first,
    required this.fresh,
    required this.onNavigate,
  });

  final String shop;
  final OpenJob? first;
  final bool fresh;
  final ValueChanged<String> onNavigate;

  @override
  Widget build(BuildContext context) {
    final job = first;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        MvGreeting(shop),
        const SizedBox(height: 4),
        if (job == null)
          Text(
            fresh ? context.tr('np.promise') : context.mv('sh.caughtUpHint'),
            style: mvSoft,
          )
        else ...<Widget>[
          Text(sellerJobWords(context, job).$1, style: mvSoft),
          MvLink(
            sellerJobWords(context, job).$2,
            key: const ValueKey<String>('home-first-need'),
            onPressed: () => doSellerJob(context, job.key, onNavigate),
          ),
        ],
      ],
    );
  }
}
