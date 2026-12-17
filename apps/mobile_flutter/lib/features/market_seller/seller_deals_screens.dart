import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../data/market/deals.dart';
import '../../design/components/pills.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../market_deals/contract_tile.dart';
import '../market_deals/deal_inbox.dart';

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
  const SellerContractsScreen({super.key});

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
                : Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: <Widget>[
                      for (final contract in contracts)
                        ContractTile(
                          contract: contract,
                          side: 'SELLER',
                          onChanged: () => ref.invalidate(contractsProvider),
                        ),
                    ],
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

class SellerRequestsScreen extends ConsumerStatefulWidget {
  const SellerRequestsScreen({super.key});

  @override
  ConsumerState<SellerRequestsScreen> createState() =>
      _SellerRequestsScreenState();
}

class _SellerRequestsScreenState extends ConsumerState<SellerRequestsScreen> {
  String? _error;

  Future<void> _decide(String path, {Map<String, dynamic>? body}) async {
    setState(() => _error = null);
    try {
      await ref.read(dealsRepositoryProvider).decide(path, body: body);
    } on ApiError catch (error) {
      if (mounted) setState(() => _error = error.displayMessage);
    }
    ref
      ..invalidate(dealRequestsProvider('applications'))
      ..invalidate(dealRequestsProvider('sample-requests'));
  }

  Future<void> _claim(String id, {required bool approve}) async {
    setState(() => _error = null);
    try {
      await ref
          .read(earningsRepositoryProvider)
          .decideClaim(id, approve: approve);
    } on ApiError catch (error) {
      if (mounted) setState(() => _error = error.displayMessage);
    }
    ref.invalidate(pendingClaimsProvider);
  }

  @override
  Widget build(BuildContext context) {
    final bangla = activeAppLocale == AppLocale.bn;
    final applications =
        (ref.watch(dealRequestsProvider('applications')).asData?.value ??
                const <DealRequest>[])
            .where((row) => row.state == 'PENDING')
            .toList();
    final claims =
        ref.watch(pendingClaimsProvider).asData?.value ??
        const <Map<String, dynamic>>[];
    final samples =
        (ref.watch(dealRequestsProvider('sample-requests')).asData?.value ??
                const <DealRequest>[])
            .where((row) => row.state == 'PENDING')
            .toList();
    Widget row(
      DealRequest item,
      String approvePath,
      String declinePath,
      String approveLabel,
    ) => ListCardRow(
      icon: Icons.person_outline_rounded,
      title: item.counterpart.label,
      subtitle: <String>[
        item.title(bangla: bangla),
        if (item.district != null) item.district!,
        if (item.note != null) item.note!,
      ].join(' · '),
      trailing: Wrap(
        spacing: 2,
        children: <Widget>[
          IconButton(
            tooltip: approveLabel,
            icon: const Icon(Icons.check_circle_outline_rounded),
            color: EcomsbdColors.green,
            onPressed: () => unawaited(_decide(approvePath)),
          ),
          IconButton(
            tooltip: context.tr('deal.decline'),
            icon: const Icon(Icons.cancel_outlined),
            color: EcomsbdColors.red,
            onPressed: () =>
                unawaited(_decide(declinePath, body: <String, dynamic>{})),
          ),
        ],
      ),
    );
    return _Page(
      title: context.tr('deal.seller.requests'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          if (_error != null)
            Text(
              _error!,
              style: EcomsbdType.caption.copyWith(color: EcomsbdColors.red),
            ),
          if (claims.isNotEmpty) ...<Widget>[
            GroupTitle(context.tr('earn.claims.title')),
            ListCard(
              children: <Widget>[
                for (final claim in claims)
                  ListCardRow(
                    icon: Icons.flag_outlined,
                    title: '${claim['order_number']}',
                    subtitle: <String>[
                      if (claim['creator_handle'] != null)
                        '@${claim['creator_handle']}',
                      if (claim['note'] != null) '${claim['note']}',
                    ].join(' · '),
                    trailing: Wrap(
                      spacing: 2,
                      children: <Widget>[
                        IconButton(
                          tooltip: context.tr('deal.approve'),
                          icon: const Icon(Icons.check_circle_outline_rounded),
                          color: EcomsbdColors.green,
                          onPressed: () => unawaited(
                            _claim('${claim['id']}', approve: true),
                          ),
                        ),
                        IconButton(
                          tooltip: context.tr('deal.decline'),
                          icon: const Icon(Icons.cancel_outlined),
                          color: EcomsbdColors.red,
                          onPressed: () => unawaited(
                            _claim('${claim['id']}', approve: false),
                          ),
                        ),
                      ],
                    ),
                  ),
              ],
            ),
            const SizedBox(height: EcomsbdSpacing.md),
          ],
          if (applications.isEmpty && samples.isEmpty && claims.isEmpty)
            GlassCard(
              child: EmptyState(
                icon: Icons.inbox_outlined,
                title: context.tr('deal.seller.requestsEmpty'),
                message: context.tr('mkt.creators.description'),
              ),
            ),
          if (applications.isNotEmpty) ...<Widget>[
            GroupTitle(context.tr('deal.applications')),
            ListCard(
              children: <Widget>[
                for (final item in applications)
                  row(
                    item,
                    '/market/applications/${item.id}/approve',
                    '/market/applications/${item.id}/decline',
                    context.tr('deal.approve'),
                  ),
              ],
            ),
            const SizedBox(height: EcomsbdSpacing.md),
          ],
          if (samples.isNotEmpty) ...<Widget>[
            GroupTitle(context.tr('deal.seller.samples')),
            ListCard(
              children: <Widget>[
                for (final item in samples)
                  row(
                    item,
                    '/market/sample-requests/${item.id}/approve',
                    '/market/sample-requests/${item.id}/decline',
                    context.tr('deal.seller.sendSample'),
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}

class SellerInboxScreen extends StatelessWidget {
  const SellerInboxScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return _Page(
      title: context.tr('deal.seller.inbox'),
      child: const DealInboxList(),
    );
  }
}

/// Network-first P7: the seller's Messages tab, the creator chats as a tab
/// body (no back button; the bottom bar is the way out).
class SellerMessagesTab extends StatelessWidget {
  const SellerMessagesTab({super.key});

  @override
  Widget build(BuildContext context) {
    return ListView(
      key: const ValueKey<String>('seller-messages'),
      padding: EdgeInsets.fromLTRB(
        EcomsbdSpacing.page,
        EcomsbdLayout.shellTopPadding(context),
        EcomsbdSpacing.page,
        EcomsbdSpacing.bottomNavClearance,
      ),
      children: <Widget>[
        PageHeader(
          title: context.tr('np.messagesTitle'),
          description: context.tr('np.messagesHint'),
        ),
        const DealInboxList(),
      ],
    );
  }
}
