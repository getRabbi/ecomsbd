import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/last_answers.dart';
import '../../data/market/market.dart';
import '../../design/components/navigation.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../hire/opportunity_screens.dart';
import '../market_deals/deal_inbox.dart';
import '../market_trust/trust_views.dart';
import '../market_v2/mv_ui.dart';
import '../network/network_widgets.dart';
import 'creator_onboarding.dart';
import 'discovery_feed.dart';
import 'earnings_view.dart';
import 'profile_card.dart';
import 'setup_steps.dart';
import 'studio_page.dart';
import 'studio_phone_home.dart';
import 'studio_settings.dart';
import 'work_view.dart';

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
    // Until the profile is done, Home carries the onboarding; then it is its own page. The
    // onboarding itself starts from the real profile only, never from a kept one.
    if (destination == MarketDestination.home &&
        ref
                .orLast(
                  ref.watch(creatorProfileProvider),
                  '/market/creator/profile',
                  CreatorProfile.fromJson,
                )
                .asData
                ?.value
                .nextStep ==
            CreatorStep.done) {
      return StudioPhoneHome(onNavigate: onNavigate ?? (_) {});
    }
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
      content = destination == MarketDestination.home
          ? Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                const ApprovalBanner(),
                feed,
                const StudioShortcuts(),
              ],
            )
          : feed;
    } else if (destination == MarketDestination.deals ||
        destination == MarketDestination.work) {
      content = WorkView(onNavigate: onNavigate);
    } else if (destination == MarketDestination.inbox) {
      content = const DealInboxList();
    } else if (destination == MarketDestination.earnings) {
      content = EarningsView(onNavigate: onNavigate);
    } else if (destination == MarketDestination.profile) {
      content = MvSideScope(
        side: MvSide.creator,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            const CreatorProfileCard(),
            const ProfileScoreCard(),
            const SizedBox(height: EcomsbdSpacing.md),
            ListCard(
              children: <Widget>[
                ListCardRow(
                  key: const ValueKey<String>('studio-settings'),
                  icon: Icons.tune_rounded,
                  title: context.tr('settings.title'),
                  onTap: () => unawaited(
                    openStudio<void>(context, const StudioSettingsScreen()),
                  ),
                ),
              ],
            ),
            const SizedBox(height: EcomsbdSpacing.md),
            const CreatorTrustView(),
          ],
        ),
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
