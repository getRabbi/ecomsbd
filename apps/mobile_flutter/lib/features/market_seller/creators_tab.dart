import 'package:flutter/material.dart';

import '../../design/components/navigation.dart';
import '../../design/components/pills.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';

/// The seller's "Creators" section (V5 spec §5.4).
///
/// WP-M0.5 ships the door only: the tab (or the More row) appears for a shop
/// whose market is on, and lands here until the M1 screens replace it.
class CreatorsTab extends StatelessWidget {
  const CreatorsTab({super.key});

  @override
  Widget build(BuildContext context) {
    return ListView(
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
        GlassCard(
          child: EmptyState(
            icon: MarketDestination.creators.icon,
            title: context.tr('mkt.soon'),
            message: context.tr('mkt.creators.soon'),
          ),
        ),
      ],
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
