import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../app/providers.dart';
import '../../data/analytics/analytics_providers.dart';
import '../../data/network/seller_home.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../../widgets/brand/ecoms_refresh.dart';
import '../hire/hire_page.dart';
import '../market_money/seller_money_screen.dart';
import '../market_seller/post_listing_screen.dart';
import '../market_seller/seller_deals_screens.dart';
import '../market_trust/trust_views.dart';
import '../billing/fee_widgets.dart';
import '../billing/plans_card.dart';
import 'network_widgets.dart';

/// The seller's Home on the phone (network-first P7, `SellerPhone.dc.html`):
/// greeting and promise, Invite creators / Post a deal, "Your jobs today",
/// the navy Workstation strip once the Workstation is used, and the invite
/// card. Honest only (D13): every number is real, an empty day says so.
class SellerPhoneHome extends ConsumerWidget {
  const SellerPhoneHome({required this.onNavigate, super.key});

  final ValueChanged<String> onNavigate;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final profile = ref.watch(authControllerProvider).profile;
    final shop = profile?.activeTenant?.name ?? '';
    return EcomsRefresh(
      onRefresh: () async {
        ref
          ..invalidate(sellerTodayProvider)
          ..invalidate(homeMetricsProvider);
      },
      child: ListView(
        key: const ValueKey<String>('seller-phone-home'),
        padding: EdgeInsets.fromLTRB(
          EcomsbdSpacing.page,
          EcomsbdLayout.shellTopPadding(context),
          EcomsbdSpacing.page,
          EcomsbdSpacing.bottomNavClearance,
        ),
        children: <Widget>[
          Text(
            context.tr('np.welcome', <String, Object?>{'shop': shop}),
            style: EcomsbdType.pageTitle,
          ),
          const SizedBox(height: EcomsbdSpacing.xs),
          Text(context.tr('np.promise'), style: EcomsbdType.body),
          const SizedBox(height: EcomsbdSpacing.md),
          Wrap(
            spacing: EcomsbdSpacing.sm,
            runSpacing: EcomsbdSpacing.sm,
            children: <Widget>[
              FilledButton.icon(
                key: const ValueKey<String>('home-invite'),
                onPressed: () => unawaited(_invite(context, ref, shop)),
                icon: const Icon(Icons.person_add_alt_1_rounded),
                label: Text(context.tr('np.inviteCreators')),
              ),
              OutlinedButton.icon(
                key: const ValueKey<String>('home-post-deal'),
                onPressed: () => unawaited(
                  Navigator.of(context).push(
                    MaterialPageRoute<void>(
                      builder: (_) => const PostListingScreen(),
                    ),
                  ),
                ),
                icon: const Icon(Icons.add_rounded),
                label: Text(context.tr('np.postDeal')),
              ),
            ],
          ),
          const SizedBox(height: EcomsbdSpacing.md),
          const OfferBanner(),
          const FeeChangeBanner(),
          const RequestAccessCard(),
          _TodayCard(onNavigate: onNavigate),
          if ((profile?.workstationUsed ?? false) &&
              (profile?.can('money.view') ?? false))
            _WorkstationStrip(onOpen: () => onNavigate('workstation')),
          _InviteCard(shop: shop),
        ],
      ),
    );
  }
}

/// Copy the shop's invite link (the button at the top and the card's own).
Future<String?> _link(BuildContext context, WidgetRef ref) async {
  try {
    return await ref.read(sellerNetworkRepositoryProvider).inviteLink();
  } on Object catch (error) {
    if (context.mounted) {
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(SnackBar(content: Text(errorText(error))));
    }
    return null;
  }
}

Future<void> _invite(BuildContext context, WidgetRef ref, String shop) async {
  final url = await _link(context, ref);
  if (url == null || !context.mounted) return;
  await Clipboard.setData(ClipboardData(text: url));
  if (context.mounted) {
    ScaffoldMessenger.of(
      context,
    ).showSnackBar(SnackBar(content: Text(context.tr('np.copied'))));
  }
}

class _TodayCard extends ConsumerWidget {
  const _TodayCard({required this.onNavigate});

  final ValueChanged<String> onNavigate;

  void _push(BuildContext context, Widget screen) => unawaited(
    Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => screen)),
  );

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final today = ref.watch(sellerTodayProvider);
    final jobs = today.asData?.value.jobs;
    return Padding(
      padding: const EdgeInsets.only(bottom: EcomsbdSpacing.md),
      child: Column(
        key: const ValueKey<String>('home-today'),
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          GroupTitle(context.tr('np.todayTitle')),
          if (jobs == null)
            const Padding(
              padding: EdgeInsets.all(EcomsbdSpacing.md),
              child: Center(child: EcomsLogoLoader(size: 72)),
            )
          else if (jobs.isEmpty)
            GlassCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    context.tr('np.caughtUp'),
                    style: EcomsbdType.bodyStrong,
                  ),
                  const SizedBox(height: EcomsbdSpacing.xs),
                  Text(
                    context.tr('np.caughtUpHint'),
                    style: EcomsbdType.caption,
                  ),
                ],
              ),
            )
          else
            ListCard(
              children: <Widget>[
                for (final (job, count) in jobs)
                  ListCardRow(
                    key: ValueKey<String>('today-${job.name}'),
                    icon: switch (job) {
                      TodayJob.ship => Icons.local_shipping_outlined,
                      TodayJob.requests => Icons.how_to_reg_outlined,
                      TodayJob.statement => Icons.receipt_long_outlined,
                      TodayJob.messages => Icons.forum_outlined,
                      TodayJob.reviews => Icons.rate_review_outlined,
                    },
                    title: context.tr('np.${_key(job)}', <String, Object?>{
                      'n': localDigits(count),
                    }),
                    trailing: Text(
                      context.tr('np.${_key(job)}Action'),
                      style: EcomsbdType.bodyStrong.copyWith(
                        color: EcomsbdColors.orange,
                      ),
                    ),
                    onTap: () => switch (job) {
                      TodayJob.ship => onNavigate('orders:confirmed'),
                      TodayJob.requests => _push(
                        context,
                        const SellerRequestsScreen(),
                      ),
                      TodayJob.statement => _push(
                        context,
                        const SellerMoneyScreen(),
                      ),
                      TodayJob.messages => onNavigate('messages'),
                      TodayJob.reviews => _push(
                        context,
                        const SellerTrustScreen(),
                      ),
                    },
                  ),
              ],
            ),
        ],
      ),
    );
  }

  static String _key(TodayJob job) => switch (job) {
    TodayJob.ship => 'ship',
    TodayJob.requests => 'requests',
    TodayJob.statement => 'statement',
    TodayJob.messages => 'messages',
    TodayJob.reviews => 'reviews',
  };
}

/// "In your Workstation today": only for a shop that uses its Workstation,
/// and only its own two numbers; everything else stays in there (D2).
class _WorkstationStrip extends ConsumerWidget {
  const _WorkstationStrip({required this.onOpen});

  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final metrics = ref.watch(homeMetricsProvider).asData?.value.value;
    if (metrics == null) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(bottom: EcomsbdSpacing.md),
      child: Material(
        color: EcomsbdColors.navy,
        borderRadius: BorderRadius.circular(EcomsbdRadii.card.topLeft.x),
        child: InkWell(
          key: const ValueKey<String>('home-ws-strip'),
          onTap: onOpen,
          borderRadius: BorderRadius.circular(EcomsbdRadii.card.topLeft.x),
          child: Padding(
            padding: const EdgeInsets.all(EcomsbdSpacing.md),
            child: Row(
              children: <Widget>[
                Expanded(
                  child: Text(
                    context.tr('np.wsToday', <String, Object?>{
                      'orders': metrics.ordersToday,
                      'delivered': metrics.deliveredToday,
                    }),
                    style: EcomsbdType.body.copyWith(color: Colors.white),
                  ),
                ),
                const SizedBox(width: EcomsbdSpacing.sm),
                Text(
                  context.tr('np.open'),
                  style: EcomsbdType.bodyStrong.copyWith(color: Colors.white),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _InviteCard extends ConsumerWidget {
  const _InviteCard({required this.shop});

  final String shop;

  Future<void> _whatsapp(BuildContext context, WidgetRef ref) async {
    final url = await _link(context, ref);
    if (url == null || !context.mounted) return;
    final text = context.tr('np.inviteText', <String, Object?>{
      'shop': shop,
      'url': url,
    });
    await launchUrl(
      Uri.https('wa.me', '/', <String, String>{'text': text}),
      mode: LaunchMode.externalApplication,
    );
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return GlassCard(
      key: const ValueKey<String>('home-invite-card'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(context.tr('np.inviteTitle'), style: EcomsbdType.sectionTitle),
          const SizedBox(height: EcomsbdSpacing.xs),
          Text(context.tr('np.inviteBody'), style: EcomsbdType.body),
          const SizedBox(height: EcomsbdSpacing.sm),
          Wrap(
            spacing: EcomsbdSpacing.sm,
            runSpacing: EcomsbdSpacing.sm,
            children: <Widget>[
              OutlinedButton(
                key: const ValueKey<String>('invite-copy'),
                onPressed: () => unawaited(_invite(context, ref, shop)),
                child: Text(context.tr('np.copyLink')),
              ),
              OutlinedButton(
                key: const ValueKey<String>('invite-whatsapp'),
                onPressed: () => unawaited(_whatsapp(context, ref)),
                child: Text(context.tr('np.whatsapp')),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
