import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../data/market/analytics.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../creator_studio/discovery_feed.dart'
    show DiscoveryEvents, ImpressionProbe;

/// The seller's Creators feed on the phone (ANALYTICS_PROMPT M1–M8, A-4): the same
/// tabs as the web (For you · Following · New creators · Saved), cards with reasons
/// and "Why this?", Invite / Save / Follow / Not interested (with a reason, then Undo).
/// Impressions count once half a card has been on screen for a second.
class SellerFeedScreen extends ConsumerStatefulWidget {
  const SellerFeedScreen({super.key});

  @override
  ConsumerState<SellerFeedScreen> createState() => _SellerFeedScreenState();
}

class _SellerFeedScreenState extends ConsumerState<SellerFeedScreen> {
  late final DiscoveryEvents _events;
  final List<SellerFeedPage> _pages = <SellerFeedPage>[];
  String _tab = sellerFeedSurfaces.first;
  ApiError? _error;
  bool _loading = false;
  int _generation = 0;

  @override
  void initState() {
    super.initState();
    _events = DiscoveryEvents.to(
      ref.read(analyticsRepositoryProvider).sellerEvents,
    );
    unawaited(_load(reset: true));
  }

  @override
  void dispose() {
    _events.dispose();
    super.dispose();
  }

  Future<void> _load({bool reset = false}) async {
    final generation = reset ? ++_generation : _generation;
    final cursor = reset || _pages.isEmpty ? null : _pages.last.nextCursor;
    setState(() {
      _loading = true;
      _error = null;
      if (reset) _pages.clear();
    });
    try {
      final page = await ref
          .read(analyticsRepositoryProvider)
          .sellerFeed(_tab, cursor: cursor);
      if (!mounted || generation != _generation) return;
      setState(() => _pages.add(page));
    } on ApiError catch (error) {
      if (mounted && generation == _generation) setState(() => _error = error);
    } finally {
      if (mounted && generation == _generation) {
        setState(() => _loading = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final first = _pages.isEmpty ? null : _pages.first;
    final entries = <(SellerFeedItem, SellerFeedPage)>[
      for (final page in _pages)
        for (final item in page.items) (item, page),
    ];
    final next = _pages.isEmpty ? null : _pages.last.nextCursor;
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('sf.title'))),
      body: NotificationListener<ScrollNotification>(
        onNotification: (n) {
          if (next != null && !_loading && n.metrics.extentAfter < 400) {
            unawaited(_load());
          }
          return false;
        },
        child: ListView(
          key: const ValueKey<String>('seller-feed'),
          padding: const EdgeInsets.all(EcomsbdSpacing.page),
          children: <Widget>[
            Text(
              context.tr('sf.subtitle'),
              style: Theme.of(context).textTheme.bodySmall,
            ),
            const SizedBox(height: EcomsbdSpacing.sm),
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: Row(
                children: <Widget>[
                  for (final tab in sellerFeedSurfaces)
                    Padding(
                      padding: const EdgeInsets.only(right: 6),
                      child: ChoiceChip(
                        label: Text(context.tr('sf.tab.$tab')),
                        selected: _tab == tab,
                        onSelected: (_) {
                          setState(() => _tab = tab);
                          unawaited(_load(reset: true));
                        },
                      ),
                    ),
                ],
              ),
            ),
            const SizedBox(height: EcomsbdSpacing.md),
            if (first != null && first.followers > 0)
              Padding(
                padding: const EdgeInsets.only(bottom: EcomsbdSpacing.sm),
                child: Text(
                  first.followers == 1
                      ? context.tr('sf.followYouOne')
                      : context.tr('sf.followYou', <String, Object?>{
                          'n': first.followers,
                        }),
                ),
              ),
            if (first?.completeness case final meter?
                when (meter['done'] as num? ?? 0) <
                    (meter['total'] as num? ?? 0))
              Padding(
                padding: const EdgeInsets.only(bottom: EcomsbdSpacing.sm),
                child: GlassCard(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(
                        context.tr('sf.better', <String, Object?>{
                          'done': meter['done'],
                          'total': meter['total'],
                        }),
                      ),
                      const SizedBox(height: 6),
                      LinearProgressIndicator(
                        value:
                            (meter['done'] as num).toDouble() /
                            (meter['total'] as num).toDouble(),
                      ),
                      const SizedBox(height: 6),
                      Text(
                        (meter['missing'] as List<dynamic>? ??
                                const <dynamic>[])
                            .map((f) => context.tr('sf.field.$f'))
                            .join(' · '),
                        style: Theme.of(context).textTheme.bodySmall,
                      ),
                    ],
                  ),
                ),
              ),
            if (_error != null)
              GlassCard(
                child: EmptyState(
                  icon: Icons.person_search_outlined,
                  title: context.tr('mkt.loadFailed'),
                  message: _error!.displayMessage,
                  actionLabel: context.tr('common.retry'),
                  onAction: () => unawaited(_load(reset: true)),
                ),
              )
            else if (entries.isEmpty && _loading)
              const Center(child: EcomsLogoLoader(size: 72))
            else if (entries.isEmpty)
              GlassCard(
                child: EmptyState(
                  icon: Icons.person_search_outlined,
                  title: context.tr('sf.empty.$_tab'),
                  message: context.tr('sf.rail.howBody'),
                ),
              )
            else
              for (final (item, page) in entries)
                Padding(
                  key: ValueKey<String>('${page.requestId}:${item.position}'),
                  padding: const EdgeInsets.only(bottom: EcomsbdSpacing.sm),
                  child: item.kind == 'BENCHMARK'
                      ? _Benchmark(item: item)
                      : ImpressionProbe(
                          onSeen: () {
                            if (_events.seenOnce(
                              page.requestId,
                              item.creatorId,
                            )) {
                              _events.track(<String, dynamic>{
                                'type': 'impression',
                                'creator_tenant_id': item.creatorId,
                                'surface': page.eventSurface,
                                'request_id': page.requestId,
                                'position': item.position,
                              });
                            }
                          },
                          child: SellerCreatorCard(
                            item: item,
                            page: page,
                            events: _events,
                          ),
                        ),
                ),
          ],
        ),
      ),
    );
  }
}

class _Benchmark extends StatelessWidget {
  const _Benchmark({required this.item});

  final SellerFeedItem item;

  @override
  Widget build(BuildContext context) {
    final p = item.params;
    String taka(Object? paisa) => '৳${((paisa as num? ?? 0) / 100).round()}';
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(
            context.tr('sf.bench', <String, Object?>{
              'category': '${p['category'] ?? ''}'.replaceAll('-', ' '),
              'low': taka(p['low_paisa']),
              'high': taka(p['high_paisa']),
            }),
            style: const TextStyle(fontWeight: FontWeight.w600),
          ),
          Text(
            context.tr('sf.benchHint', <String, Object?>{'n': p['shops']}),
            style: Theme.of(context).textTheme.bodySmall,
          ),
        ],
      ),
    );
  }
}

class SellerCreatorCard extends ConsumerStatefulWidget {
  const SellerCreatorCard({
    required this.item,
    required this.page,
    required this.events,
    super.key,
  });

  final SellerFeedItem item;
  final SellerFeedPage page;
  final DiscoveryEvents events;

  @override
  ConsumerState<SellerCreatorCard> createState() => _SellerCreatorCardState();
}

class _SellerCreatorCardState extends ConsumerState<SellerCreatorCard> {
  late bool _saved = widget.item.saved;
  late bool _following = widget.item.following;
  bool _invited = false;
  bool _why = false;
  bool _hidden = false;

  Future<bool> _act(String action, {String? listingId, String? reason}) async {
    try {
      await ref
          .read(analyticsRepositoryProvider)
          .sellerAction(
            action,
            widget.item.creatorId,
            listingId: listingId,
            reason: reason,
            surface: widget.page.eventSurface,
            requestId: widget.page.requestId,
            position: widget.item.position,
          );
      return true;
    } on ApiError catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(error.displayMessage)));
      }
      return false;
    }
  }

  Future<void> _hide() async {
    final reason = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      builder: (sheet) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            ListTile(title: Text(sheet.tr('sf.hideTitle'))),
            for (final r in sellerHideReasons)
              ListTile(
                key: ValueKey<String>('hide-$r'),
                title: Text(sheet.tr('sf.hide.$r')),
                onTap: () => Navigator.of(sheet).pop(r),
              ),
          ],
        ),
      ),
    );
    if (reason == null || !await _act('hide', reason: reason) || !mounted) {
      return;
    }
    setState(() => _hidden = true);
  }

  @override
  Widget build(BuildContext context) {
    final item = widget.item;
    String tr(String key, [Map<String, Object?>? vars]) =>
        context.tr(key, vars);
    if (_hidden) {
      return GlassCard(
        child: Row(
          children: <Widget>[
            Expanded(child: Text(context.tr('sf.hidden'))),
            TextButton(
              onPressed: () async {
                if (await _act('unhide') && mounted) {
                  setState(() => _hidden = false);
                }
              },
              child: Text(context.tr('sf.undo')),
            ),
          ],
        ),
      );
    }
    final listing = '${item.params['listing_title'] ?? ''}';
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(item.name, style: Theme.of(context).textTheme.titleMedium),
          Text(
            '@${item.handle} · ${context.tr('sf.level', <String, Object?>{'n': item.level})}',
            style: Theme.of(context).textTheme.bodySmall,
          ),
          const SizedBox(height: 4),
          Text(
            kindLine(item, tr),
            style: const TextStyle(fontWeight: FontWeight.w600),
          ),
          if (item.explore)
            Text(
              context.tr('sf.explore'),
              style: Theme.of(context).textTheme.bodySmall,
            ),
          const SizedBox(height: 4),
          Wrap(
            spacing: 6,
            runSpacing: 4,
            children: <Widget>[
              for (final reason in item.why.take(3))
                Chip(
                  visualDensity: VisualDensity.compact,
                  label: Text(
                    reasonText(reason, tr),
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
            ],
          ),
          TextButton(
            key: const ValueKey<String>('why-this'),
            onPressed: () {
              setState(() => _why = !_why);
              if (_why) {
                widget.events.track(<String, dynamic>{
                  'type': 'open',
                  'creator_tenant_id': item.creatorId,
                  'surface': widget.page.eventSurface,
                  'request_id': widget.page.requestId,
                  'position': item.position,
                });
              }
            },
            child: Text(context.tr('sf.whyThis')),
          ),
          if (_why)
            for (final reason in item.why)
              Padding(
                padding: const EdgeInsets.only(bottom: 2),
                child: Text(
                  '• ${reasonText(reason, tr)}',
                  style: Theme.of(context).textTheme.bodySmall,
                ),
              ),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: <Widget>[
              FilledButton(
                onPressed:
                    !widget.page.hasListing ||
                        item.inviteListingId == null ||
                        _invited
                    ? null
                    : () async {
                        if (await _act(
                              'invite',
                              listingId: item.inviteListingId,
                            ) &&
                            mounted) {
                          setState(() => _invited = true);
                        }
                      },
                child: Text(
                  !widget.page.hasListing || item.inviteListingId == null
                      ? context.tr('sf.postListing')
                      : _invited
                      ? context.tr('sf.invited')
                      : listing.isEmpty
                      ? context.tr('sf.invite')
                      : context.tr('sf.inviteTo', <String, Object?>{
                          'listing': listing,
                        }),
                  overflow: TextOverflow.ellipsis,
                ),
              ),
              OutlinedButton(
                onPressed: () async {
                  if (await _act(_saved ? 'unsave' : 'save') && mounted) {
                    setState(() => _saved = !_saved);
                  }
                },
                child: Text(context.tr(_saved ? 'sf.saved' : 'sf.save')),
              ),
              OutlinedButton(
                onPressed: () async {
                  if (await _act(_following ? 'unfollow' : 'follow') &&
                      mounted) {
                    setState(() => _following = !_following);
                  }
                },
                child: Text(
                  context.tr(_following ? 'sf.following' : 'sf.follow'),
                ),
              ),
              TextButton(
                key: const ValueKey<String>('not-interested'),
                onPressed: () => unawaited(_hide()),
                child: Text(context.tr('sf.hide')),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
