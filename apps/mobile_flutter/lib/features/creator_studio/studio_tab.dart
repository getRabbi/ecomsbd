import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/device/kom_effect.dart';
import '../../data/hire/work.dart';
import '../../data/market/market.dart';
import '../../design/components/navigation.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../hire/hire_screens.dart';
import '../hire/opportunity_screens.dart';
import '../market_deals/deal_inbox.dart';
import '../market_trust/trust_views.dart';
import '../network/network_widgets.dart';
import 'creator_onboarding.dart';
import 'discovery_feed.dart';
import 'earnings_view.dart';
import 'profile_card.dart';
import 'studio_deals.dart';
import 'studio_phone_home.dart';

/// One tab of the creator workspace (V5 spec §5.3): Feed, Deals, Earnings,
/// Inbox or Profile.
///
/// WP "Two personas": the Creator Studio's tabs are Home (the approval
/// checklist while support reviews the Studio, Messages and Brands, then the
/// Feed's content), Opportunities, My work (Deals' content), Earnings and
/// Profile.
///
/// The Feed tab carries onboarding until the profile is complete (WP-M1.1),
/// then the discovery feed (WP-M5.8); Deals and Inbox are Phase M2's screens;
/// Earnings is M3/M4's; Profile carries the level, reviews and the
/// leaderboard (WP-M6.1).
class StudioTab extends ConsumerWidget {
  const StudioTab({required this.destination, super.key, this.onNavigate});

  final MarketDestination destination;

  /// Opens another Studio tab by name (`opportunities`, `earnings`).
  final ValueChanged<String>? onNavigate;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final Widget content;
    if (destination == MarketDestination.opportunities) {
      content = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          const ApprovalBanner(),
          ...opportunityFeed(context, ref),
        ],
      );
    } else if (destination == MarketDestination.feed ||
        destination == MarketDestination.home) {
      final feed = ref
          .watch(creatorProfileProvider)
          .when(
            data: (profile) => profile.nextStep == CreatorStep.done
                ? const StudioFeed()
                : CreatorOnboarding(
                    key: ValueKey<CreatorStep>(profile.nextStep),
                    profile: profile,
                    onChanged: () => ref.invalidate(creatorProfileProvider),
                  ),
            loading: () => const Padding(
              padding: EdgeInsets.all(EcomsbdSpacing.xl),
              child: Center(child: EcomsLogoLoader(size: 72)),
            ),
            error: (_, _) => GlassCard(
              child: EmptyState(
                icon: destination.icon,
                title: context.tr('mkt.loadFailed'),
                message: context.tr('mkt.studio.feed'),
                actionLabel: context.tr('common.retry'),
                onAction: () => ref.invalidate(creatorProfileProvider),
              ),
            ),
          );
      // P7: once the profile is done, Home is the phone Home (earnings,
      // deals for you); until then it carries the onboarding.
      final done =
          ref.watch(creatorProfileProvider).asData?.value.nextStep ==
          CreatorStep.done;
      content = destination == MarketDestination.home
          ? Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                const ApprovalBanner(),
                if (done)
                  StudioPhoneHome(onNavigate: onNavigate ?? (_) {})
                else
                  feed,
                const StudioShortcuts(),
              ],
            )
          : feed;
    } else if (destination == MarketDestination.deals ||
        destination == MarketDestination.work) {
      content = ref.watch(creatorHireProvider)
          ? Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                // V6 WP-H2.5: paid work next to commission deals.
                ListCard(
                  children: <Widget>[
                    ListCardRow(
                      key: const ValueKey<String>('studio-opportunities'),
                      icon: Icons.campaign_outlined,
                      title: context.tr('hire.w.opportunities'),
                      onTap: () => unawaited(
                        Navigator.of(context).push(
                          MaterialPageRoute<void>(
                            builder: (_) => const OpportunitiesScreen(),
                          ),
                        ),
                      ),
                    ),
                    ListCardRow(
                      key: const ValueKey<String>('studio-hires'),
                      icon: Icons.work_outline_rounded,
                      title: context.tr('hire.w.myHires'),
                      onTap: () => unawaited(
                        Navigator.of(context).push(
                          MaterialPageRoute<void>(
                            builder: (_) => const HiresScreen(),
                          ),
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: EcomsbdSpacing.md),
                const MyDealsView(),
              ],
            )
          : const MyDealsView();
    } else if (destination == MarketDestination.inbox) {
      content = const DealInboxList();
    } else if (destination == MarketDestination.earnings) {
      content = const EarningsView();
    } else if (destination == MarketDestination.profile) {
      content = const Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          CreatorProfileCard(),
          CreatorTrustView(),
          KomEffectSwitch(),
        ],
      );
    } else {
      content = GlassCard(
        child: EmptyState(
          icon: destination.icon,
          title: context.tr('mkt.soon'),
          message: context.tr('mkt.studio.soon'),
        ),
      );
    }
    return ListView(
      padding: EdgeInsets.fromLTRB(
        EcomsbdSpacing.page,
        EcomsbdLayout.shellTopPadding(context),
        EcomsbdSpacing.page,
        EcomsbdSpacing.bottomNavClearance,
      ),
      children: <Widget>[
        PageHeader(
          eyebrow: context.tr('mkt.studio.eyebrow'),
          title: destination.labelIn(context),
          description: context.tr('mkt.studio.${destination.name}'),
        ),
        content,
      ],
    );
  }
}
