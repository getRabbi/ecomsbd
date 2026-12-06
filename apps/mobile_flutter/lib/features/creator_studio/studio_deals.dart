import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../core/money.dart';
import '../../data/market/deals.dart';
import '../../data/market/market.dart';
import '../../design/components/pills.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../market_deals/contract_tile.dart';
import '../market_deals/deal_inbox.dart';

final _feedCategoriesProvider =
    FutureProvider.autoDispose<List<MarketCategory>>((ref) {
      return ref.watch(marketRepositoryProvider).categories();
    });

/// The interim Studio feed (WP-M2.5): live deals, newest first, with category
/// chips. The ranked feed (For you, Trending, New, Following) is WP-M5.8.
class StudioFeed extends ConsumerStatefulWidget {
  const StudioFeed({super.key});

  @override
  ConsumerState<StudioFeed> createState() => _StudioFeedState();
}

class _StudioFeedState extends ConsumerState<StudioFeed> {
  String? _category;

  Future<void> _open(FeedDeal deal) async {
    await Navigator.of(context).push(
      MaterialPageRoute<void>(builder: (_) => DealDetailScreen(deal: deal)),
    );
    ref.invalidate(dealFeedProvider(_category));
  }

  @override
  Widget build(BuildContext context) {
    final bangla = activeAppLocale == AppLocale.bn;
    final categories =
        ref.watch(_feedCategoriesProvider).asData?.value ??
        const <MarketCategory>[];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        SizedBox(
          height: 44,
          child: ListView(
            scrollDirection: Axis.horizontal,
            children: <Widget>[
              Padding(
                padding: const EdgeInsets.only(right: 6),
                child: ChoiceChip(
                  label: Text(context.tr('deal.feed.all')),
                  selected: _category == null,
                  onSelected: (_) => setState(() => _category = null),
                ),
              ),
              for (final category in categories)
                Padding(
                  padding: const EdgeInsets.only(right: 6),
                  child: ChoiceChip(
                    label: Text(bangla ? category.nameBn : category.nameEn),
                    selected: _category == category.slug,
                    onSelected: (_) =>
                        setState(() => _category = category.slug),
                  ),
                ),
            ],
          ),
        ),
        const SizedBox(height: EcomsbdSpacing.md),
        ref
            .watch(dealFeedProvider(_category))
            .when(
              data: (deals) => deals.isEmpty
                  ? GlassCard(
                      child: EmptyState(
                        icon: Icons.local_offer_outlined,
                        title: context.tr('deal.feed.empty'),
                        message: context.tr('mkt.studio.feed'),
                      ),
                    )
                  : ListCard(
                      children: <Widget>[
                        for (final deal in deals)
                          ListCardRow(
                            icon: Icons.local_offer_outlined,
                            title: deal.title(bangla: bangla),
                            subtitle:
                                '${context.tr('deal.perDelivered', <String, Object?>{'amount': Money(deal.perDeliveredPaisa).format()})} · ${deal.sellerName}',
                            trailing: deal.myStatus == null
                                ? null
                                : Text(
                                    context.tr('deal.feed.taken'),
                                    style: EcomsbdType.caption.copyWith(
                                      color: EcomsbdColors.green,
                                    ),
                                  ),
                            onTap: () => unawaited(_open(deal)),
                          ),
                      ],
                    ),
              loading: () => const Center(child: CircularProgressIndicator()),
              error: (_, _) => GlassCard(
                child: EmptyState(
                  icon: Icons.local_offer_outlined,
                  title: context.tr('mkt.loadFailed'),
                  message: context.tr('mkt.studio.feed'),
                  actionLabel: context.tr('common.retry'),
                  onAction: () => ref.invalidate(dealFeedProvider(_category)),
                ),
              ),
            ),
      ],
    );
  }
}

/// A deal as the creator sees it (V5 §5.3.3-4): what it pays, then the one
/// next step — take (one confirm), apply, accept an invite — and, once the
/// contract exists, the share panel.
class DealDetailScreen extends ConsumerStatefulWidget {
  const DealDetailScreen({required this.deal, super.key});

  final FeedDeal deal;

  @override
  ConsumerState<DealDetailScreen> createState() => _DealDetailScreenState();
}

class _DealDetailScreenState extends ConsumerState<DealDetailScreen> {
  bool _busy = false;
  bool _confirming = false;
  String? _message;

  Future<void> _run(Future<void> Function(DealsRepository) action) async {
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      await action(ref.read(dealsRepositoryProvider));
      ref.invalidate(standingProvider(widget.deal.id));
    } on ApiError catch (error) {
      if (mounted) setState(() => _message = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _chat() async {
    final id = await ref
        .read(dealsRepositoryProvider)
        .openThread(widget.deal.id);
    if (!mounted) return;
    await Navigator.of(
      context,
    ).push(MaterialPageRoute<void>(builder: (_) => ThreadScreen(threadId: id)));
  }

  @override
  Widget build(BuildContext context) {
    final bangla = activeAppLocale == AppLocale.bn;
    final deal = widget.deal;
    final amount = Money(deal.perDeliveredPaisa).format();
    final standing = ref.watch(standingProvider(deal.id));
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
            eyebrow: deal.sellerName,
            title: deal.title(bangla: bangla),
            description: context.tr('deal.perDelivered', <String, Object?>{
              'amount': amount,
            }),
          ),
          if (_message != null)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Text(_message!, style: EcomsbdType.caption),
            ),
          standing.when(
            data: (value) => _next(context, value, amount, bangla),
            loading: () => const Center(child: CircularProgressIndicator()),
            error: (_, _) => GlassCard(
              child: EmptyState(
                icon: Icons.local_offer_outlined,
                title: context.tr('mkt.loadFailed'),
                message: context.tr('mkt.studio.feed'),
                actionLabel: context.tr('common.retry'),
                onAction: () => ref.invalidate(standingProvider(deal.id)),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _next(
    BuildContext context,
    Standing value,
    String amount,
    bool bangla,
  ) {
    final live = value.live;
    final children = <Widget>[];
    if (live != null) {
      children.add(
        ContractTile(
          contract: live,
          side: 'CREATOR',
          onChanged: () => ref.invalidate(standingProvider(widget.deal.id)),
        ),
      );
    } else if (!value.ready) {
      children.add(Text(context.tr('deal.notReady'), style: EcomsbdType.body));
    } else if (value.inviteId != null) {
      children.addAll(<Widget>[
        Text(context.tr('deal.invite.title'), style: EcomsbdType.sectionTitle),
        const SizedBox(height: 8),
        FilledButton(
          onPressed: _busy
              ? null
              : () => unawaited(
                  _run((repo) => repo.acceptInvite(value.inviteId!)),
                ),
          child: Text(context.tr('deal.invite.accept')),
        ),
        TextButton(
          onPressed: _busy
              ? null
              : () => unawaited(
                  _run((repo) => repo.declineInvite(value.inviteId!)),
                ),
          child: Text(context.tr('deal.invite.decline')),
        ),
      ]);
    } else if (value.eligibilityProblem != null) {
      children.add(
        Text(context.tr('deal.notEligible'), style: EcomsbdType.body),
      );
    } else if (value.dealMode == 'APPROVAL') {
      children.add(
        value.applicationState == 'PENDING'
            ? Text(context.tr('deal.applied'), style: EcomsbdType.body)
            : FilledButton(
                onPressed: _busy
                    ? null
                    : () =>
                          unawaited(_run((repo) => repo.apply(widget.deal.id))),
                child: Text(context.tr('deal.apply')),
              ),
      );
    } else if (_confirming) {
      children.add(
        GlassCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Text(
                context.tr('deal.confirmTitle'),
                style: EcomsbdType.sectionTitle,
              ),
              const SizedBox(height: 6),
              Text(
                context.tr('deal.confirmBody', <String, Object?>{
                  'amount': amount,
                }),
                style: EcomsbdType.body,
              ),
              const SizedBox(height: EcomsbdSpacing.md),
              FilledButton(
                onPressed: _busy
                    ? null
                    : () =>
                          unawaited(_run((repo) => repo.take(widget.deal.id))),
                child: Text(context.tr('deal.confirm')),
              ),
            ],
          ),
        ),
      );
    } else {
      children.add(
        FilledButton(
          onPressed: () => setState(() => _confirming = true),
          child: Text(context.tr('deal.take')),
        ),
      );
    }
    if (value.ready) {
      children.add(
        TextButton(
          onPressed: _busy ? null : () => unawaited(_chat()),
          child: Text(context.tr('deal.message')),
        ),
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: children,
    );
  }
}

/// "My deals" (V5 §5.3.6): invites waiting for an answer, then every contract.
class MyDealsView extends ConsumerWidget {
  const MyDealsView({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final bangla = activeAppLocale == AppLocale.bn;
    final invites =
        ref.watch(dealRequestsProvider('invites')).asData?.value ??
        const <DealRequest>[];
    final pending = invites.where((invite) => invite.state == 'PENDING');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        if (pending.isNotEmpty) ...<Widget>[
          GroupTitle(context.tr('deal.invites')),
          ListCard(
            children: <Widget>[
              for (final invite in pending)
                ListCardRow(
                  icon: Icons.mail_outline_rounded,
                  title: invite.title(bangla: bangla),
                  subtitle:
                      '${invite.counterpart.name} · ${rateLabel(invite.terms)}',
                  trailing: TextButton(
                    onPressed: () async {
                      try {
                        await ref
                            .read(dealsRepositoryProvider)
                            .acceptInvite(invite.id);
                      } on ApiError {
                        // The row stays; the deal page explains why.
                      }
                      ref
                        ..invalidate(dealRequestsProvider('invites'))
                        ..invalidate(contractsProvider);
                    },
                    child: Text(context.tr('deal.invite.accept')),
                  ),
                ),
            ],
          ),
          const SizedBox(height: EcomsbdSpacing.md),
        ],
        ref
            .watch(contractsProvider)
            .when(
              data: (contracts) => contracts.isEmpty
                  ? GlassCard(
                      child: EmptyState(
                        icon: Icons.handshake_outlined,
                        title: context.tr('deal.mine.empty'),
                        message: context.tr('mkt.studio.deals'),
                      ),
                    )
                  : Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: <Widget>[
                        for (final contract in contracts)
                          ContractTile(
                            contract: contract,
                            side: 'CREATOR',
                            onChanged: () => ref.invalidate(contractsProvider),
                          ),
                      ],
                    ),
              loading: () => const Center(child: CircularProgressIndicator()),
              error: (_, _) => GlassCard(
                child: EmptyState(
                  icon: Icons.handshake_outlined,
                  title: context.tr('mkt.loadFailed'),
                  message: context.tr('mkt.studio.deals'),
                  actionLabel: context.tr('common.retry'),
                  onAction: () => ref.invalidate(contractsProvider),
                ),
              ),
            ),
      ],
    );
  }
}
