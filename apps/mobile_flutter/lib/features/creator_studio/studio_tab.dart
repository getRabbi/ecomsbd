import 'package:flutter/material.dart';

import '../../design/components/navigation.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';

/// One tab of the creator workspace (V5 spec §5.3): Feed, Deals, Earnings,
/// Inbox or Profile.
///
/// WP-M0.5 ships the creator shell with these placeholders; the M1-M5 screens
/// replace them one by one.
class StudioTab extends StatelessWidget {
  const StudioTab({required this.destination, super.key});

  final MarketDestination destination;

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
          eyebrow: context.tr('mkt.studio.eyebrow'),
          title: destination.labelIn(context),
          description: context.tr('mkt.studio.${destination.name}'),
        ),
        GlassCard(
          child: EmptyState(
            icon: destination.icon,
            title: context.tr('mkt.soon'),
            message: context.tr('mkt.studio.soon'),
          ),
        ),
      ],
    );
  }
}
