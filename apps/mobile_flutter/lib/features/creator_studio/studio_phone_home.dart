import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/hire/work.dart';
import '../../data/last_answers.dart';
import '../../data/market/deals.dart';
import '../../data/market/market.dart';
import '../../data/market/market_v2.dart';
import '../../data/market/market_v2_api.dart';
import '../../data/market/trust.dart';
import '../../data/network/features.dart';
import '../../data/network/network_access.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_refresh.dart';
import '../market_v2/deal_cards.dart';
import '../market_v2/mv_ui.dart';
import '../market_v2/profile_parts.dart' show openLink;
import '../market_v2/studio_home.dart';
import '../market_v2/today.dart';
import '../network/network_widgets.dart';
import 'paid_campaigns.dart';
import 'setup_steps.dart';

/// The creator's Home on the phone (Marketplace V2), once the profile is complete: Today,
/// the money, what waits, the deals that fit, sharing, the five of the day, the level and
/// who looked; then what was here before. Every number is real; a block without data is not
/// drawn. The list is lazy, so a block reads only when it comes near the screen (D13).
class StudioPhoneHome extends ConsumerWidget {
  const StudioPhoneHome({required this.onNavigate, super.key});

  final ValueChanged<String> onNavigate;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final me = ref.watch(authControllerProvider).profile;
    final profile = ref
        .orLast(
          ref.watch(creatorProfileProvider),
          '/market/creator/profile',
          CreatorProfile.fromJson,
        )
        .valueOrNull;
    final reading = ref.orLast(
      ref.watch(todayProvider),
      '/market/today',
      TodayAnswer.new,
    );
    final today = reading.valueOrNull;
    final counts = ref
        .orLast(
          ref.watch(creatorCountsProvider),
          '/market/creator/counts',
          (json) => json,
        )
        .valueOrNull;
    final access = ref
        .orLast(
          ref.watch(networkAccessProvider),
          '/network/access',
          (json) => json,
        )
        .valueOrNull;
    final approved = creatorGate(me) == Gate.open;
    final name = firstNameOf(
      (profile?.displayName ?? me?.activeTenant?.name ?? '').trim(),
    );
    final handle = profile?.handle ?? '';
    final orders = (counts?['orders_week'] as num?)?.toInt() ?? 0;
    final matches = today?.matches;
    final noPhoto = jsonStrings(
      jsonMap(access?['strength'])['missing'],
    ).contains('photo');

    return MvSideScope(
      side: MvSide.creator,
      child: EcomsRefresh(
        onRefresh: () async {
          ref
            ..invalidate(todayProvider)
            ..invalidate(creatorCountsProvider)
            ..invalidate(creatorHomeFeedProvider)
            ..invalidate(earningsSummaryProvider)
            ..invalidate(contractsProvider)
            ..invalidate(trustProvider)
            ..invalidate(profileViewsProvider)
            ..invalidate(opportunitiesProvider)
            ..invalidate(networkAccessProvider);
        },
        child: Builder(
          builder: (context) => ListView(
            key: const ValueKey<String>('studio-phone-home'),
            padding: EdgeInsets.fromLTRB(
              mvPage,
              EcomsbdLayout.shellTopPadding(context),
              mvPage,
              EcomsbdSpacing.bottomNavClearance,
            ),
            children: <Widget>[
              MvGreeting(name),
              const SizedBox(height: 4),
              Text(
                orders > 0
                    ? context.mv('mv.st.orders', <String, Object?>{'n': orders})
                    : context.tr('nst.promise'),
                style: mvSoft,
              ),
              if (approved &&
                  handle.isNotEmpty &&
                  (profile?.publicPage ?? true)) ...<Widget>[
                const SizedBox(height: mvGap),
                MvButton(
                  context.mv('mv.st.asShop'),
                  key: const ValueKey<String>('studio-as-shop'),
                  onPressed: () =>
                      unawaited(openLink('https://ecomsbd.com/@$handle')),
                ),
              ],
              const SizedBox(height: mvBlockGap),
              // The setup line says what is left; a server without it, the old checklist.
              if (access?['setup'] is Map)
                const SetupLineCard()
              else ...<Widget>[
                const ApprovalBanner(),
                if (approved && noPhoto) MvBlock(const PhotoCard()),
              ],
              MvBlock(const PaidCampaigns()),
              // The place of Today: nothing below it jumps, or reads too early.
              if (reading.isLoading && today == null)
                MvBlock(const MvWait(height: 230)),
              if (today != null) MvBlock(StudioToday(answer: today)),
              MvBlock(MoneyPanel(onNavigate: onNavigate)),
              MvBlock(WaitingForYou(onNavigate: onNavigate)),
              MvBlock(_Deals(onSeeAll: () => onNavigate('opportunities'))),
              MvBlock(const ShareAndEarn()),
              if (matches != null && matches.deals.isNotEmpty)
                MvBlock(
                  DealDeck(
                    matches,
                    key: ValueKey<String>('matches-${matches.nextAt}'),
                  ),
                ),
              MvBlock(LevelPanel(onSee: () => onNavigate('profile'))),
              MvBlock(ProfileViews(onEdit: () => onNavigate('profile'))),
              const StudioShortcuts(),
              if (!ref.watch(creatorHireProvider)) const _Early(),
            ],
          ),
        ),
      ),
    );
  }
}

class _Deals extends ConsumerWidget {
  const _Deals({required this.onSeeAll});

  final VoidCallback onSeeAll;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final answer = ref.orLast(
      ref.watch(creatorHomeFeedProvider),
      '/discovery/feed',
      (json) => json,
    );
    final feed = answer.valueOrNull;
    if (feed != null) return DealsForYou(feed: feed, onSeeAll: onSeeAll);
    return answer.hasError
        ? MvError(
            answer.error!,
            onRetry: () => ref.invalidate(creatorHomeFeedProvider),
          )
        : const MvWait(height: 400);
  }
}

/// The paid-briefs note while paid work is not open.
class _Early extends StatelessWidget {
  const _Early();

  @override
  Widget build(BuildContext context) => GlassCard(
    key: const ValueKey<String>('studio-early'),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(context.tr('nst.early'), style: EcomsbdType.eyebrow),
        const SizedBox(height: EcomsbdSpacing.xs),
        Text(context.tr('nst.earlyBody'), style: EcomsbdType.body),
      ],
    ),
  );
}
