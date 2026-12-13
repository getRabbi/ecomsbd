import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/hire/explore.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../hire/campaign_screens.dart';
import '../hire/hire_screens.dart';
import '../market_money/seller_money_screen.dart';
import '../market_trust/trust_views.dart';
import '../network/shop_profile_screen.dart';
import '../settings/settings_screen.dart';

/// The network's More tab (network-first D4, P7): Payments, Shop profile,
/// Campaigns, Hires, reviews, Settings, and the Workstation. Paid work that
/// is not open yet says so instead of disappearing (D7).
class NetworkMoreScreen extends ConsumerWidget {
  const NetworkMoreScreen({required this.onNavigate, super.key});

  final ValueChanged<String> onNavigate;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final hire = ref.watch(hireAvailableProvider);
    final used =
        ref.watch(authControllerProvider).profile?.workstationUsed ?? false;
    void push(Widget screen) => unawaited(
      Navigator.of(
        context,
      ).push(MaterialPageRoute<void>(builder: (_) => screen)),
    );
    return ListView(
      key: const ValueKey<String>('network-more'),
      padding: EdgeInsets.fromLTRB(
        EcomsbdSpacing.page,
        EcomsbdLayout.shellTopPadding(context),
        EcomsbdSpacing.page,
        EcomsbdSpacing.bottomNavClearance,
      ),
      children: <Widget>[
        PageHeader(
          title: context.tr('np.moreTitle'),
          description: context.tr('np.moreHint'),
        ),
        ListCard(
          children: <Widget>[
            ListCardRow(
              key: const ValueKey<String>('more-payments'),
              icon: Icons.account_balance_wallet_outlined,
              title: context.tr('np.payments'),
              subtitle: context.tr('np.paymentsSub'),
              onTap: () => push(const SellerMoneyScreen()),
            ),
            ListCardRow(
              key: const ValueKey<String>('more-shop-profile'),
              icon: Icons.storefront_outlined,
              title: context.tr('np.shopProfile'),
              subtitle: context.tr('np.shopProfileSub'),
              onTap: () => push(const ShopProfileScreen()),
            ),
            ListCardRow(
              key: const ValueKey<String>('more-campaigns'),
              icon: Icons.campaign_outlined,
              title: context.tr('np.campaigns'),
              subtitle: context.tr(hire ? 'np.campaignsSub' : 'np.early'),
              enabled: hire,
              onTap: hire ? () => push(const HireCampaignsScreen()) : null,
            ),
            ListCardRow(
              key: const ValueKey<String>('more-hires'),
              icon: Icons.work_outline_rounded,
              title: context.tr('np.hires'),
              subtitle: context.tr(hire ? 'np.hiresSub' : 'np.early'),
              enabled: hire,
              onTap: hire ? () => push(const HiresScreen()) : null,
            ),
            ListCardRow(
              key: const ValueKey<String>('more-trust'),
              icon: Icons.verified_outlined,
              title: context.tr('np.trust'),
              subtitle: context.tr('np.trustSub'),
              onTap: () => push(const SellerTrustScreen()),
            ),
            ListCardRow(
              key: const ValueKey<String>('more-settings'),
              icon: Icons.settings_outlined,
              title: context.tr('np.settings'),
              subtitle: context.tr('np.settingsSub'),
              onTap: () => push(const SettingsScreen()),
            ),
          ],
        ),
        const SizedBox(height: EcomsbdSpacing.md),
        ListCard(
          children: <Widget>[
            ListCardRow(
              key: const ValueKey<String>('more-workstation'),
              icon: Icons.storefront_rounded,
              title: context.tr(
                used ? 'np.workstation' : 'np.setUpWorkstation',
              ),
              subtitle: context.tr(used ? 'np.wsSub' : 'np.wsSetUpSub'),
              onTap: () => onNavigate('workstation'),
            ),
          ],
        ),
      ],
    );
  }
}
