import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../core/money.dart';
import '../../data/hire/explore.dart';
import '../../design/components/pills.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../market_trust/trust_views.dart';
import 'growth_widgets.dart';
import 'hire_seen.dart';

const _platforms = <String, String>{
  'youtube': 'YouTube',
  'facebook_page': 'Facebook Page',
  'instagram': 'Instagram',
  'tiktok': 'TikTok',
};

/// Seller Explore on the phone (V6 spec §3.2, WP-H1.4): search, filter, sort,
/// save to a shortlist and compare up to four creators.
class ExploreScreen extends ConsumerStatefulWidget {
  const ExploreScreen({super.key});

  @override
  ConsumerState<ExploreScreen> createState() => _ExploreScreenState();
}

class _ExploreScreenState extends ConsumerState<ExploreScreen> {
  ExploreFilter _filter = const ExploreFilter();
  final List<String> _chosen = <String>[];
  String? _message;

  Future<void> _save(String handle) async {
    setState(() => _message = null);
    final name = context.tr('hire.ex.lists');
    try {
      final repository = ref.read(exploreRepositoryProvider);
      final lists = await repository.shortlists();
      final target =
          lists.firstOrNull ?? await repository.createShortlist(name);
      await repository.save(target.id, handle);
      ref.invalidate(shortlistsProvider);
    } on ApiError catch (error) {
      if (mounted) setState(() => _message = error.displayMessage);
    }
  }

  void _compare(String handle) => setState(() {
    if (!_chosen.remove(handle) && _chosen.length < maxCompare) {
      _chosen.add(handle);
    }
  });

  @override
  Widget build(BuildContext context) {
    final creators = ref.watch(exploreProvider(_filter));
    final saved = <String>{
      for (final list
          in ref.watch(shortlistsProvider).asData?.value ?? const <Shortlist>[])
        ...list.handles,
    };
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
          EcomsbdSpacing.bottomNavClearance,
        ),
        children: <Widget>[
          PageHeader(
            eyebrow: context.tr('mkt.creators.eyebrow'),
            title: context.tr('hire.ex.title'),
            description: context.tr('hire.ex.subtitle'),
          ),
          const SpotlightRail(),
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: TextButton.icon(
              key: const ValueKey<String>('explore-boards'),
              icon: const Icon(Icons.leaderboard_outlined),
              label: Text(context.tr('hire.g.boards')),
              onPressed: () => unawaited(
                Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => const LeaderboardScreen(),
                  ),
                ),
              ),
            ),
          ),
          _filters(context),
          if (_message != null) ...<Widget>[
            const SizedBox(height: EcomsbdSpacing.sm),
            Text(_message!),
          ],
          if (_chosen.length >= 2) ...<Widget>[
            const SizedBox(height: EcomsbdSpacing.sm),
            FilledButton.icon(
              key: const ValueKey<String>('explore-compare'),
              icon: const Icon(Icons.compare_arrows),
              label: Text(
                context.tr('hire.ex.comparing', <String, Object?>{
                  'n': _chosen.length,
                }),
              ),
              onPressed: () => unawaited(
                Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) =>
                        CompareScreen(handles: List<String>.of(_chosen)),
                  ),
                ),
              ),
            ),
          ],
          const SizedBox(height: EcomsbdSpacing.md),
          ...creators.when(
            data: (items) => items.isEmpty
                ? <Widget>[
                    GlassCard(
                      child: EmptyState(
                        icon: Icons.person_search_outlined,
                        title: context.tr('hire.ex.empty'),
                        message: context.tr('hire.ex.emptyHint'),
                      ),
                    ),
                  ]
                : <Widget>[
                    for (final creator in items)
                      Padding(
                        padding: const EdgeInsets.only(
                          bottom: EcomsbdSpacing.sm,
                        ),
                        child: HireSeen(
                          key: ValueKey<String>('seen-${creator.handle}'),
                          surface: 'explore',
                          id: creator.handle,
                          child: CreatorCard(
                            creator: creator,
                            saved: saved.contains(creator.handle),
                            comparing: _chosen.contains(creator.handle),
                            onSave: () => unawaited(_save(creator.handle)),
                            onCompare: () => _compare(creator.handle),
                          ),
                        ),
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
                  message: context.tr('hire.ex.subtitle'),
                  actionLabel: context.tr('common.retry'),
                  onAction: () => ref.invalidate(exploreProvider(_filter)),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _filters(BuildContext context) => GlassCard(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        TextField(
          key: const ValueKey<String>('explore-search'),
          decoration: InputDecoration(
            labelText: context.tr('hire.ex.search'),
            prefixIcon: const Icon(Icons.search),
          ),
          textInputAction: TextInputAction.search,
          onSubmitted: (q) => setState(() => _filter = _filter.copyWith(q: q)),
        ),
        const SizedBox(height: EcomsbdSpacing.sm),
        DropdownButtonFormField<String?>(
          initialValue: _filter.platform,
          isExpanded: true,
          items: <DropdownMenuItem<String?>>[
            DropdownMenuItem<String?>(child: Text(context.tr('hire.ex.any'))),
            for (final entry in _platforms.entries)
              DropdownMenuItem<String?>(
                value: entry.key,
                child: Text(entry.value),
              ),
          ],
          onChanged: (value) =>
              setState(() => _filter = _filter.copyWith(platform: () => value)),
        ),
        const SizedBox(height: EcomsbdSpacing.sm),
        DropdownButtonFormField<String>(
          initialValue: _filter.sort,
          isExpanded: true,
          decoration: InputDecoration(labelText: context.tr('hire.ex.sort')),
          items: <DropdownMenuItem<String>>[
            for (final sort in exploreSorts)
              DropdownMenuItem<String>(
                value: sort,
                child: Text(
                  context.tr('hire.ex.sort.$sort'),
                  overflow: TextOverflow.ellipsis,
                ),
              ),
          ],
          onChanged: (value) =>
              setState(() => _filter = _filter.copyWith(sort: value)),
        ),
        const SizedBox(height: EcomsbdSpacing.sm),
        Wrap(
          spacing: EcomsbdSpacing.sm,
          children: <Widget>[
            FilterChip(
              key: const ValueKey<String>('explore-verified'),
              label: Text(context.tr('hire.ex.verified')),
              selected: _filter.verified,
              onSelected: (on) =>
                  setState(() => _filter = _filter.copyWith(verified: on)),
            ),
            FilterChip(
              label: Text(context.tr('hire.ex.available')),
              selected: _filter.available,
              onSelected: (on) =>
                  setState(() => _filter = _filter.copyWith(available: on)),
            ),
          ],
        ),
      ],
    ),
  );
}

/// One creator: name, the leading channel with its source label, price from.
class CreatorCard extends StatelessWidget {
  const CreatorCard({
    required this.creator,
    super.key,
    this.saved = false,
    this.comparing = false,
    this.onSave,
    this.onCompare,
  });

  final ExploreCreator creator;
  final bool saved;
  final bool comparing;
  final VoidCallback? onSave;
  final VoidCallback? onCompare;

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final lead = creator.lead;
    final price = creator.rateFromPaisa;
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(creator.displayName, style: text.titleMedium),
          Text('@${creator.handle}', style: text.bodySmall),
          RatingBadge(
            average: creator.ratingAvg,
            reviews: creator.reviews,
            title: creator.displayName,
            path:
                '/network/creators/${Uri.encodeComponent(creator.handle)}/reviews',
          ),
          if (lead != null) ...<Widget>[
            const SizedBox(height: EcomsbdSpacing.xs),
            Text(
              <String>[
                _platforms[lead.platform] ?? lead.platform,
                if (lead.followers != null)
                  context.tr('hire.ex.followers', <String, Object?>{
                    'n': lead.followers,
                  }),
                if (lead.medianViews != null)
                  context.tr('hire.ex.views', <String, Object?>{
                    'n': lead.medianViews,
                  }),
              ].join(' · '),
            ),
            Text(
              context.tr(
                lead.verified ? 'hire.ex.source.yes' : 'hire.ex.source.no',
              ),
              style: text.bodySmall,
            ),
          ],
          const SizedBox(height: EcomsbdSpacing.xs),
          Text(
            price == null
                ? context.tr('hire.ex.noPrice')
                : context.tr('hire.ex.from', <String, Object?>{
                    'price': Money(price).format(),
                  }),
            style: text.titleSmall,
          ),
          BadgeChips(codes: creator.badges),
          if (creator.reasons.isNotEmpty)
            Text(
              creator.reasons
                  .where(exploreReasons.contains)
                  .map((r) => context.tr('hire.ex.reason.$r'))
                  .join(' · '),
              style: text.bodySmall,
            ),
          if (onSave != null || onCompare != null)
            Wrap(
              spacing: EcomsbdSpacing.sm,
              children: <Widget>[
                if (onSave != null)
                  TextButton.icon(
                    key: ValueKey<String>('save-${creator.handle}'),
                    icon: Icon(saved ? Icons.bookmark : Icons.bookmark_outline),
                    label: Text(
                      context.tr(saved ? 'hire.ex.saved' : 'hire.ex.save'),
                    ),
                    onPressed: saved ? null : onSave,
                  ),
                if (onCompare != null)
                  FilterChip(
                    key: ValueKey<String>('compare-${creator.handle}'),
                    label: Text(context.tr('hire.ex.compare')),
                    selected: comparing,
                    onSelected: (_) => onCompare!(),
                  ),
              ],
            ),
        ],
      ),
    );
  }
}

/// The chosen creators one under the other: a phone has no room side by side.
class CompareScreen extends ConsumerWidget {
  const CompareScreen({required this.handles, super.key});

  final List<String> handles;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return EcomsbdScaffold(
      topBar: GlassTopBar(
        leading: GlassBackPill(onPressed: () => Navigator.of(context).pop()),
        actions: const <Widget>[],
      ),
      child: FutureBuilder<List<ExploreCreator>>(
        future: ref.read(exploreRepositoryProvider).compare(handles),
        builder: (context, snapshot) => ListView(
          padding: EdgeInsets.fromLTRB(
            EcomsbdSpacing.page,
            EcomsbdLayout.shellTopPadding(context),
            EcomsbdSpacing.page,
            EcomsbdSpacing.bottomNavClearance,
          ),
          children: <Widget>[
            PageHeader(
              eyebrow: context.tr('hire.ex.title'),
              title: context.tr('hire.ex.compare'),
            ),
            if (snapshot.hasError)
              Text(context.tr('mkt.loadFailed'))
            else if (!snapshot.hasData)
              const Center(child: EcomsLogoLoader(size: 72))
            else
              for (final creator in snapshot.data!)
                Padding(
                  padding: const EdgeInsets.only(bottom: EcomsbdSpacing.sm),
                  child: CreatorCard(creator: creator),
                ),
          ],
        ),
      ),
    );
  }
}
