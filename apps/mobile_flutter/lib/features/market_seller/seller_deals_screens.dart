import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/market/deals.dart';
import '../../design/components/pills.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../market_deals/contract_tile.dart';

/// The seller's deal screens on the phone (WP-M2.5): contracts, the requests
/// waiting on the shop (applications, samples) and the creator inbox. Each is
/// a page pushed from the Creators tab.
class _Page extends StatelessWidget {
  const _Page({required this.title, required this.child});

  final String title;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return EcomsbdScaffold(
      topBar: GlassTopBar(
        leading: GlassBackPill(onPressed: () => Navigator.of(context).pop()),
        actions: const <Widget>[],
      ),
      child: ListView(
        padding: EdgeInsets.fromLTRB(
          EcomsbdSpacing.page,
          EcomsbdLayout.shellTopPadding(context),
          EcomsbdSpacing.page,
          EcomsbdSpacing.xl,
        ),
        children: <Widget>[
          PageHeader(
            eyebrow: context.tr('mkt.creators.eyebrow'),
            title: title,
            description: context.tr('mkt.creators.description'),
          ),
          child,
        ],
      ),
    );
  }
}

class SellerContractsScreen extends ConsumerWidget {
  const SellerContractsScreen({super.key, this.reviewsFor});

  /// The deal a review notice is about.
  final String? reviewsFor;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return _Page(
      title: context.tr('deal.seller.contracts'),
      child: ref
          .watch(contractsProvider)
          .when(
            data: (contracts) => contracts.isEmpty
                ? GlassCard(
                    child: EmptyState(
                      icon: Icons.handshake_outlined,
                      title: context.tr('deal.seller.contractsEmpty'),
                      message: context.tr('mkt.creators.description'),
                    ),
                  )
                : ContractTiles(
                    contracts: contracts,
                    side: 'SELLER',
                    reviewsFor: reviewsFor,
                  ),
            loading: () => const Center(child: EcomsLogoLoader(size: 72)),
            error: (_, _) => GlassCard(
              child: EmptyState(
                icon: Icons.handshake_outlined,
                title: context.tr('mkt.loadFailed'),
                message: context.tr('mkt.creators.description'),
                actionLabel: context.tr('common.retry'),
                onAction: () => ref.invalidate(contractsProvider),
              ),
            ),
          ),
    );
  }
}
