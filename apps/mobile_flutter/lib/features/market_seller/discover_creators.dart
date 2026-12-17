import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../data/market/discovery.dart';
import '../../data/market/market.dart';
import '../../design/components/pills.dart';
import '../../design/components/seller_blocks.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';

const _top = 10;

/// "Discover creators" on the phone (V5 §4.9, WP-M5.8): for one live deal,
/// the creators most likely to sell it with the reasons, one-tap invites and
/// "Invite top 10" (Starter and above, a daily cap per deal); below, creators
/// like the shop's best creator so far.
class DiscoverCreatorsScreen extends ConsumerStatefulWidget {
  const DiscoverCreatorsScreen({super.key});

  @override
  ConsumerState<DiscoverCreatorsScreen> createState() =>
      _DiscoverCreatorsScreenState();
}

class _DiscoverCreatorsScreenState
    extends ConsumerState<DiscoverCreatorsScreen> {
  String? _chosen;
  final Set<String> _invited = <String>{};
  InviteTopResult? _result;
  bool _needsPlan = false;
  bool _busy = false;
  String? _message;

  Future<void> _run(Future<void> Function() action) async {
    setState(() {
      _busy = true;
      _message = null;
      _needsPlan = false;
    });
    try {
      await action();
    } on ApiError catch (error) {
      if (!mounted) return;
      setState(() {
        if (error.statusCode == 402) {
          _needsPlan = true;
        } else {
          _message = error.displayMessage;
        }
      });
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _invite(String listingId, String handle) => _run(() async {
    await ref.read(discoveryRepositoryProvider).invite(listingId, handle);
    if (mounted) setState(() => _invited.add(handle));
  });

  Future<void> _inviteTop(String listingId) => _run(() async {
    final result = await ref
        .read(discoveryRepositoryProvider)
        .inviteTop(listingId, count: _top);
    if (!mounted) return;
    setState(() => _result = result);
    ref.invalidate(recommendedCreatorsProvider(listingId));
  });

  @override
  Widget build(BuildContext context) {
    final bangla = activeAppLocale == AppLocale.bn;
    final listings = ref.watch(marketListingsProvider);
    final live = <MarketListing>[
      for (final item in listings.asData?.value ?? const <MarketListing>[])
        if (item.status == 'ACTIVE') item,
    ];
    final listingId = live.any((item) => item.id == _chosen)
        ? _chosen
        : live.firstOrNull?.id;
    final children = <Widget>[];
    if (listings.hasError) {
      children.add(
        GlassCard(
          child: EmptyState(
            icon: Icons.person_search_outlined,
            title: context.tr('mkt.loadFailed'),
            message: context.tr('disc.seller.discoverHint'),
            actionLabel: context.tr('common.retry'),
            onAction: () => ref.invalidate(marketListingsProvider),
          ),
        ),
      );
    } else if (listings.isLoading) {
      children.add(const Center(child: EcomsLogoLoader(size: 72)));
    } else if (listingId == null) {
      children.add(
        GlassCard(
          child: EmptyState(
            icon: Icons.person_search_outlined,
            title: context.tr('disc.seller.none'),
            message: context.tr('disc.seller.discoverHint'),
          ),
        ),
      );
    } else {
      final recommended = ref.watch(recommendedCreatorsProvider(listingId));
      children.addAll(<Widget>[
        GlassCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              DropdownButtonFormField<String>(
                initialValue: listingId,
                isExpanded: true,
                decoration: InputDecoration(
                  labelText: context.tr('disc.seller.pickDeal'),
                ),
                items: <DropdownMenuItem<String>>[
                  for (final item in live)
                    DropdownMenuItem<String>(
                      value: item.id,
                      child: Text(
                        (bangla && (item.titleBn ?? '').isNotEmpty)
                            ? item.titleBn!
                            : item.titleEn,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                ],
                onChanged: (value) => setState(() {
                  _chosen = value;
                  _result = null;
                }),
              ),
              const SizedBox(height: EcomsbdSpacing.sm),
              FilledButton.icon(
                onPressed: _busy || (recommended.asData?.value.isEmpty ?? true)
                    ? null
                    : () => unawaited(_inviteTop(listingId)),
                icon: const Icon(Icons.group_add_outlined),
                label: Text(
                  context.tr('disc.seller.inviteTop', <String, Object?>{
                    'count': _top,
                  }),
                ),
              ),
              if (_result != null) ...<Widget>[
                const SizedBox(height: 6),
                Text(
                  context.tr('disc.seller.sent', <String, Object?>{
                    'count': _result!.sent,
                    'left': _result!.remainingToday,
                  }),
                  style: EcomsbdType.caption,
                ),
              ],
              if (_needsPlan) ...<Widget>[
                const SizedBox(height: 6),
                Text(
                  context.tr('disc.seller.needsPlan'),
                  style: EcomsbdType.caption.copyWith(
                    color: EcomsbdColors.amber,
                  ),
                ),
              ],
              if (_message != null) ...<Widget>[
                const SizedBox(height: 6),
                Text(
                  _message!,
                  style: EcomsbdType.caption.copyWith(color: EcomsbdColors.red),
                ),
              ],
            ],
          ),
        ),
        const SizedBox(height: EcomsbdSpacing.md),
        ...recommended.when(
          data: (creators) => creators.isEmpty
              ? <Widget>[
                  GlassCard(
                    child: EmptyState(
                      icon: Icons.person_search_outlined,
                      title: context.tr('disc.seller.none'),
                      message: context.tr('disc.seller.discoverHint'),
                    ),
                  ),
                ]
              : <Widget>[
                  for (final creator in creators)
                    _CreatorCard(
                      creator: creator,
                      invited: _invited.contains(creator.handle),
                      onInvite: _busy || creator.inviteCapped
                          ? null
                          : () => unawaited(_invite(listingId, creator.handle)),
                    ),
                ],
          loading: () => const <Widget>[
            Center(child: EcomsLogoLoader(size: 72)),
          ],
          error: (_, _) => <Widget>[
            GlassCard(
              child: EmptyState(
                icon: Icons.person_search_outlined,
                title: context.tr('mkt.loadFailed'),
                message: context.tr('disc.seller.discoverHint'),
                actionLabel: context.tr('common.retry'),
                onAction: () =>
                    ref.invalidate(recommendedCreatorsProvider(listingId)),
              ),
            ),
          ],
        ),
      ]);
    }
    final lookalike = ref.watch(lookalikeCreatorsProvider).asData?.value;
    children.addAll(<Widget>[
      const SizedBox(height: EcomsbdSpacing.md),
      GroupTitle(context.tr('disc.seller.lookalike')),
      if (lookalike == null || lookalike.isEmpty)
        Text(
          context.tr('disc.seller.lookalikeNone'),
          style: EcomsbdType.caption,
        )
      else
        for (final creator in lookalike)
          _CreatorCard(
            creator: creator,
            invited: _invited.contains(creator.handle),
            onInvite: listingId == null || _busy || creator.inviteCapped
                ? null
                : () => unawaited(_invite(listingId, creator.handle)),
          ),
    ]);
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
            title: context.tr('disc.seller.discover'),
            description: context.tr('disc.seller.discoverHint'),
          ),
          ...children,
        ],
      ),
    );
  }
}

class _CreatorCard extends StatelessWidget {
  const _CreatorCard({
    required this.creator,
    required this.invited,
    required this.onInvite,
  });

  final RecommendedCreator creator;
  final bool invited;
  final VoidCallback? onInvite;

  @override
  Widget build(BuildContext context) {
    final bangla = activeAppLocale == AppLocale.bn;
    return Padding(
      padding: const EdgeInsets.only(bottom: EcomsbdSpacing.sm),
      child: GlassCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            Row(
              children: <Widget>[
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(
                        creator.name.isEmpty
                            ? '@${creator.handle}'
                            : creator.name,
                        style: EcomsbdType.sectionTitle,
                        overflow: TextOverflow.ellipsis,
                      ),
                      Text(
                        '@${creator.handle} · ${context.tr('disc.seller.level', <String, Object?>{'level': creator.level})}',
                        style: EcomsbdType.caption,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ],
                  ),
                ),
                if (invited)
                  Text(
                    context.tr('deal.state.PENDING'),
                    style: EcomsbdType.caption.copyWith(
                      color: EcomsbdColors.green,
                    ),
                  )
                else
                  TextButton(
                    onPressed: onInvite,
                    child: Text(context.tr('disc.seller.inviteOne')),
                  ),
              ],
            ),
            if (creator.inviteCapped)
              Text(
                context.tr('disc.seller.capped'),
                style: EcomsbdType.caption.copyWith(color: EcomsbdColors.amber),
              ),
            if (creator.chips.isNotEmpty) ...<Widget>[
              const SizedBox(height: 6),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: <Widget>[
                  for (final chip in creator.chips)
                    DecoratedBox(
                      decoration: BoxDecoration(
                        color: EcomsbdColors.greenSoft,
                        borderRadius: BorderRadius.circular(999),
                      ),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 10,
                          vertical: 4,
                        ),
                        child: Text(
                          chip.text(bangla: bangla),
                          style: EcomsbdType.caption.copyWith(
                            color: EcomsbdColors.green,
                          ),
                        ),
                      ),
                    ),
                ],
              ),
            ],
            if (creator.niches.isNotEmpty) ...<Widget>[
              const SizedBox(height: 6),
              Text(creator.niches.join(' · '), style: EcomsbdType.caption),
            ],
          ],
        ),
      ),
    );
  }
}
