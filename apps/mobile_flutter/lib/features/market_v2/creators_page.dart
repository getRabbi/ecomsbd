import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_error.dart';
import '../../core/money.dart' show normalizeDigits;
import '../../data/hire/explore.dart';
import '../../data/hire/placements.dart';
import '../../data/market/analytics.dart';
import '../../data/market/discovery.dart';
import '../../data/market/market.dart';
import '../../data/market/market_v2.dart';
import '../../data/market/market_v2_api.dart';
import '../../data/network/features.dart';
import '../../data/network/seller_home.dart'
    show sellerNetworkRepositoryProvider;
import '../../design/components/seller_blocks.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_refresh.dart';
import '../billing/fee_widgets.dart' show OfferBanner;
import '../creator_studio/discovery_feed.dart'
    show DiscoveryEvents, ImpressionProbe;
import '../hire/ad_placement.dart';
import '../hire/growth_widgets.dart';
import '../hire/hire_page.dart' show showNotDone;
import '../hire/hire_seen.dart';
import '../market_seller/analytics_screen.dart';
import '../market_seller/discover_creators.dart';
import '../market_seller/post_listing_screen.dart';
import '../network/network_widgets.dart' show RequestAccessCard;
import 'compare.dart';
import 'creator_actions.dart';
import 'creator_card.dart';
import 'mv_ui.dart';
import 'today.dart';

const List<String> _tabs = <String>[
  ...sellerFeedSurfaces,
  'search',
  'shortlists',
];

/// The design's four orders first; the other three keep their place after them.
const Map<String, String> _sorts = <String, String>{
  'recommended': 'mv.x.sort.match',
  'lowest_price': 'mv.x.sort.price',
  'most_delivered': 'mv.x.sort.sold',
  'top_rated': 'mv.x.sort.rating',
  'best_value': 'hire.ex.sort.best_value',
  'most_views': 'hire.ex.sort.most_views',
  'new': 'hire.ex.sort.new',
};

const List<String> _platforms = <String>[
  'youtube',
  'facebook_page',
  'instagram',
  'tiktok',
];

/// Copies the shop's invite link and says so.
Future<void> copyInviteLink(BuildContext context, WidgetRef ref) async {
  final done = context.mv('mv.h.copied');
  try {
    final url = await ref.read(sellerNetworkRepositoryProvider).inviteLink();
    await Clipboard.setData(ClipboardData(text: url));
    if (context.mounted) mvToast(context, done);
  } on Object catch (error) {
    if (context.mounted) showNotDone(context, error);
  }
}

/// A matched creator was seen or opened, and where in the feed.
Map<String, dynamic> sellerEvent(
  String type,
  SellerFeedItem item,
  SellerFeedPage page,
) => <String, dynamic>{
  'type': type,
  'creator_tenant_id': item.creatorId,
  'surface': page.eventSurface,
  'request_id': page.requestId,
  'position': item.position,
};

typedef _Comparing = ({bool on, bool full, VoidCallback toggle});

/// Creators (Marketplace V2): Today on top, "What do you want made?", niches and order, and
/// one card for every creator, with Compare. On For you the matching decides; a niche, a
/// filter or another order looks among all creators. Following, New, Saved, Search all and
/// the shortlists are the other tabs.
class CreatorsV2 extends ConsumerStatefulWidget {
  const CreatorsV2({super.key});

  @override
  ConsumerState<CreatorsV2> createState() => _CreatorsV2State();
}

class _CreatorsV2State extends ConsumerState<CreatorsV2> {
  String? _wanted;
  CreatorSearch _search = const CreatorSearch();

  /// The pages of the search that are open, by their offset.
  List<int> _offsets = <int>[0];
  String? _format;
  final List<CreatorModel> _picked = <CreatorModel>[];

  // The matched feed, a cursor at a time.
  late final DiscoveryEvents _events = DiscoveryEvents.to(
    ref.read(analyticsRepositoryProvider).sellerEvents,
  );
  bool _tracked = false;
  final List<SellerFeedPage> _pages = <SellerFeedPage>[];
  String? _surface;
  Object? _feedError;
  bool _loading = false;
  int _generation = 0;

  @override
  void dispose() {
    if (_tracked) _events.dispose();
    super.dispose();
  }

  void _track(Map<String, dynamic> event) {
    _tracked = true;
    _events.track(event);
  }

  Future<void> _load({bool reset = false}) async {
    final surface = _surface;
    if (surface == null) return;
    final generation = reset ? ++_generation : _generation;
    final cursor = reset ? null : _pages.lastOrNull?.nextCursor;
    setState(() {
      _loading = true;
      _feedError = null;
      if (reset) _pages.clear();
    });
    try {
      final page = await ref
          .read(analyticsRepositoryProvider)
          .sellerFeed(surface, cursor: cursor);
      if (!mounted || generation != _generation) return;
      setState(() => _pages.add(page));
    } on ApiError catch (error) {
      if (mounted && generation == _generation) {
        setState(() => _feedError = error);
      }
    } finally {
      if (mounted && generation == _generation) {
        setState(() => _loading = false);
      }
    }
  }

  /// Reads the feed of [surface] once this build is done; the pages of another one go.
  void _show(String surface) {
    if (_surface == surface) return;
    _surface = surface;
    _pages.clear();
    _feedError = null;
    _loading = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && _surface == surface) unawaited(_load(reset: true));
    });
  }

  void _find(CreatorSearch search) => setState(() {
    _search = search;
    _offsets = <int>[0];
  });

  void _toggle(CreatorModel creator) => setState(() {
    final at = _picked.indexWhere((c) => c.handle == creator.handle);
    if (at >= 0) {
      _picked.removeAt(at);
    } else if (_picked.length < phoneCompare) {
      _picked.add(creator);
    }
  });

  _Comparing _compare(CreatorModel creator) => (
    on: _picked.any((c) => c.handle == creator.handle),
    full: _picked.length >= phoneCompare,
    toggle: () => _toggle(creator),
  );

  Future<void> _refresh() async {
    ref
      ..invalidate(todayProvider)
      ..invalidate(creatorSearchProvider)
      ..invalidate(shortlistsProvider);
    if (_surface != null) await _load(reset: true);
  }

  @override
  Widget build(BuildContext context) {
    // The feed needs a verified shop: until then the page opens on the search.
    final (:browse, deals: feedOpen) = shopAccess(
      ref.watch(authControllerProvider).profile,
    );
    final tab = _wanted ?? (!feedOpen && browse ? 'search' : 'for_you');
    final feedTab = sellerFeedSurfaces.contains(tab);
    // For you and Search all: Today, the tiles, the niches and the order.
    final main = browse && (tab == 'search' || (tab == 'for_you' && feedOpen));
    final matching = tab == 'for_you' && _search.plain;
    final shownFormat = _format ?? tileFormats.first;
    const plainSearch = CreatorSearch();
    final plain = main
        ? ref.watch(creatorSearchProvider(plainSearch)).valueOrNull
        : null;
    final lists = browse
        ? ref.watch(shortlistsProvider).valueOrNull ?? const <Shortlist>[]
        : const <Shortlist>[];
    final kept = <String>{for (final list in lists) ...list.handles};
    final next = feedTab ? _pages.lastOrNull?.nextCursor : null;
    if (feedTab && feedOpen && (tab != 'for_you' || matching)) _show(tab);

    return Stack(
      children: <Widget>[
        EcomsRefresh(
          onRefresh: _refresh,
          child: NotificationListener<ScrollNotification>(
            onNotification: (n) {
              if (next != null &&
                  !_loading &&
                  _feedError == null &&
                  n.metrics.axis == Axis.vertical &&
                  n.metrics.extentAfter < 600) {
                unawaited(_load());
              }
              return false;
            },
            child: ListView(
              key: const ValueKey<String>('creators-page'),
              padding: EdgeInsets.fromLTRB(
                mvPage,
                EcomsbdLayout.shellTopPadding(context),
                mvPage,
                EcomsbdSpacing.bottomNavClearance + (_picked.isEmpty ? 0 : 76),
              ),
              children: <Widget>[
                _Header(link: browse),
                _Tabs(
                  at: tab,
                  saved: lists.firstOrNull?.items.length ?? 0,
                  onPick: (next) => setState(() => _wanted = next),
                ),
                const SizedBox(height: mvGap),
                const OfferBanner(),
                if (feedTab ? !feedOpen : !browse) ...<Widget>[
                  const RequestAccessCard(),
                  MvNote(context.tr('net.closed')),
                ],
                if (main) ...<Widget>[
                  const _TodayPart(),
                  _FormatTiles(
                    prices: plain?.formatPrices,
                    shown: shownFormat,
                    niche: _search.niche,
                    onPick: (format) => setState(
                      () => _format = format == _format ? null : format,
                    ),
                  ),
                  const SizedBox(height: mvBlockGap),
                  _ChipsAndSort(
                    niches: nichesOf(<CreatorModel>[
                      for (final row in plain?.items ?? const <ExploreRow>[])
                        row.creator,
                    ]),
                    search: _search,
                    advanced: plain?.advancedFilters ?? false,
                    onChange: _find,
                  ),
                  const SizedBox(height: mvGap),
                ],
                if (feedTab && feedOpen && (tab != 'for_you' || matching))
                  ..._feed(context, tab)
                else if (main)
                  ..._found(
                    context,
                    kept,
                    format:
                        _format ??
                        (_search.sort == 'lowest_price' ? shownFormat : null),
                    shownFormat: shownFormat,
                  ),
                if (tab == 'shortlists' && browse)
                  _Shortlists(lists: lists, compare: _compare),
                if (tab == 'search' && browse) ...<Widget>[
                  const SizedBox(height: mvGap),
                  const MvKeep(child: SpotlightRail()),
                  Align(
                    alignment: AlignmentDirectional.centerStart,
                    child: MvButton(
                      context.tr('hire.g.boards'),
                      key: const ValueKey<String>('explore-boards'),
                      icon: Icons.leaderboard_outlined,
                      onPressed: opens(
                        context,
                        () => const LeaderboardScreen(),
                      ),
                    ),
                  ),
                ],
                if (main && feedOpen) ...<Widget>[
                  const SizedBox(height: mvGap),
                  MvPanel(
                    children: <Widget>[
                      MvHead(
                        context.mv('mv.x.none'),
                        sub: context.mv('mv.x.noneBody'),
                      ),
                      MvButton.main(
                        context.mv('mv.x.post'),
                        onPressed: opens(
                          context,
                          () => const PostListingScreen(),
                        ),
                      ),
                    ],
                  ),
                ],
                const SizedBox(height: mvGap),
                ListCard(
                  children: <Widget>[
                    ListCardRow(
                      key: const ValueKey<String>('seller-analytics'),
                      icon: Icons.insights_outlined,
                      title: context.tr('an.title'),
                      subtitle: context.tr('an.homeCard'),
                      onTap: opens(
                        context,
                        () => const SellerAnalyticsScreen(),
                      ),
                    ),
                    ListCardRow(
                      key: const ValueKey<String>('creators-discover'),
                      icon: Icons.person_search_outlined,
                      title: context.tr('disc.seller.discover'),
                      onTap: opens(
                        context,
                        () => const DiscoverCreatorsScreen(),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
        if (_picked.isNotEmpty)
          Positioned(
            left: mvPage,
            right: mvPage,
            bottom: EcomsbdSpacing.bottomNavClearance - 10,
            child: CompareTray(
              picked: _picked,
              format: _format,
              onClear: () => setState(_picked.clear),
            ),
          ),
      ],
    );
  }

  /// The matched feed of a tab: the cards, then who follows the shop and how to match better.
  List<Widget> _feed(BuildContext context, String tab) {
    final first = _pages.firstOrNull;
    final rows = <({SellerFeedItem item, SellerFeedPage page})>[
      for (final page in _pages)
        for (final item in page.items) (item: item, page: page),
    ];
    final creators = rows.where((r) => r.item.creator.isNotEmpty);
    return <Widget>[
      for (final (:item, :page) in creators)
        Padding(
          key: ValueKey<String>('${page.requestId}:${item.creatorId}'),
          padding: const EdgeInsets.only(bottom: mvGap),
          child: ImpressionProbe(
            onSeen: () {
              if (!_events.seenOnce(page.requestId, item.creatorId)) return;
              _track(sellerEvent('impression', item, page));
            },
            // Kept: a hidden creator stays hidden when the card leaves the screen.
            child: MvKeep(
              child: _FeedCard(
                item: item,
                page: page,
                format: _format,
                compare: _compare(CreatorModel.fromFeed(item.creator)),
                onOpen: () => _track(sellerEvent('open', item, page)),
              ),
            ),
          ),
        ),
      if (_feedError != null)
        MvError(
          _feedError!,
          onRetry: () => unawaited(_load(reset: _pages.isEmpty)),
        )
      else if (_loading)
        const _CardWaits()
      else if (creators.isEmpty)
        MvPanel(
          key: const ValueKey<String>('feed-empty'),
          children: <Widget>[Text(context.tr('sf.empty.$tab'), style: mvBody)],
        ),
      for (final (:item, page: _) in rows)
        if (item.kind == 'BENCHMARK')
          Padding(
            padding: const EdgeInsets.only(bottom: mvGap),
            child: _Benchmark(item),
          ),
      if (first != null) _FeedNotes(first),
    ];
  }

  /// What the search found, a page under the other.
  List<Widget> _found(
    BuildContext context,
    Set<String> kept, {
    required String? format,
    required String shownFormat,
  }) {
    final cards = <Widget>[];
    ExplorePage? last;
    for (final offset in _offsets) {
      final key = _search.copyWith(
        offset: offset,
        priceFormat: () => _search.sort == 'lowest_price' ? shownFormat : null,
      );
      final answer = ref.watch(creatorSearchProvider(key));
      final page = answer.valueOrNull;
      if (page == null) {
        cards.add(
          answer.hasError
              ? MvError(
                  answer.error!,
                  onRetry: () => ref.invalidate(creatorSearchProvider(key)),
                )
              : const _CardWaits(),
        );
        break;
      }
      last = page;
      for (final row in page.items) {
        final creator = row.creator;
        cards.add(
          Padding(
            key: ValueKey<String>('found-${creator.handle}'),
            padding: const EdgeInsets.only(bottom: mvGap),
            child: HireSeen(
              surface: 'explore',
              id: creator.handle,
              child: CreatorCard(
                Subject(creator, saved: kept.contains(creator.handle)),
                format: format,
                quote: true,
                why: row.reason == null
                    ? null
                    : context.maybe('hire.ex.reason.${row.reason}'),
                compare: _compare(creator),
                onOpen: () => ref
                    .read(hireEventsProvider)
                    .hireOpened('explore', creator.handle),
              ),
            ),
          ),
        );
      }
    }
    if (last == null) return cards;
    if (last.items.isEmpty && _offsets.length == 1) {
      // Zero results are real: a filter that fits nobody, or a network that is starting.
      final filtered = !_search.plain;
      return <Widget>[
        MvPanel(
          key: ValueKey<String>(filtered ? 'explore-none' : 'explore-joining'),
          children: <Widget>[
            MvHead(
              context.mv(filtered ? 'empty.noMatch' : 'empty.joining'),
              sub: filtered ? null : context.mv('empty.joiningBody'),
            ),
            if (filtered)
              MvButton(
                context.mv('empty.clear'),
                key: const ValueKey<String>('explore-clear'),
                onPressed: () => _find(const CreatorSearch()),
              )
            else
              MvButton.main(
                context.mv('mv.h.copy'),
                onPressed: () => unawaited(copyInviteLink(context, ref)),
              ),
          ],
        ),
      ];
    }
    final more = last.nextOffset;
    return <Widget>[
      Padding(
        padding: const EdgeInsets.only(bottom: 10),
        child: Text(
          context.mv('hire.ex.found', <String, Object?>{'n': last.total}),
          style: mvSoft,
        ),
      ),
      ...cards,
      if (more != null && !_offsets.contains(more))
        MvButton(
          context.tr('sf.more'),
          key: const ValueKey<String>('explore-more'),
          onPressed: () => setState(() => _offsets = <int>[..._offsets, more]),
        ),
    ];
  }
}

class _CardWaits extends StatelessWidget {
  const _CardWaits();

  @override
  Widget build(BuildContext context) => const Column(
    children: <Widget>[
      MvWait(height: 420),
      SizedBox(height: mvGap),
      MvWait(height: 420),
      SizedBox(height: mvGap),
    ],
  );
}

class _Header extends ConsumerWidget {
  const _Header({required this.link});

  final bool link;

  @override
  Widget build(BuildContext context, WidgetRef ref) => MvColumn(
    gap: 10,
    children: <Widget>[
      Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Semantics(
            header: true,
            child: Text(
              context.mv('mv.x.title'),
              style: EcomsbdType.screenTitle.copyWith(color: EcomsbdColors.ink),
            ),
          ),
          Text(context.mv('mv.x.sub'), style: mvSoft),
        ],
      ),
      if (link)
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: MvButton(
            context.mv('mv.x.link'),
            key: const ValueKey<String>('invite-by-link'),
            onPressed: () => unawaited(copyInviteLink(context, ref)),
          ),
        ),
      const SizedBox.shrink(),
    ],
  );
}

/// For you · Following · New creators · Saved · Search all · Shortlist.
class _Tabs extends StatelessWidget {
  const _Tabs({required this.at, required this.saved, required this.onPick});

  final String at;
  final int saved;
  final ValueChanged<String> onPick;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: const BoxDecoration(
      border: Border(bottom: BorderSide(color: EcomsbdColors.line)),
    ),
    child: MvRail(
      gap: 4,
      children: <Widget>[
        for (final tab in _tabs)
          Semantics(
            button: true,
            selected: tab == at,
            child: InkWell(
              key: ValueKey<String>('tab-$tab'),
              onTap: () => onPick(tab),
              child: Container(
                constraints: const BoxConstraints(
                  minHeight: EcomsbdTouch.minTarget,
                ),
                padding: const EdgeInsets.symmetric(horizontal: 10),
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  border: Border(
                    bottom: BorderSide(
                      width: 3,
                      color: tab == at
                          ? MvSideScope.of(context).main
                          : Colors.transparent,
                    ),
                  ),
                ),
                child: Text(
                  tab == 'shortlists'
                      ? '${context.tr('hire.ex.lists')}${saved > 0 ? ' ${context.digits(saved)}' : ''}'
                      : context.tr('sf.tab.$tab'),
                  style: mvStrong.copyWith(
                    fontSize: 14.5,
                    color: tab == at
                        ? MvSideScope.of(context).ink
                        : EcomsbdColors.soft,
                  ),
                ),
              ),
            ),
          ),
      ],
    ),
  );
}

/// Today, once it is read; a problem with it hides the rail and nothing else.
class _TodayPart extends ConsumerWidget {
  const _TodayPart();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final answer = ref.watch(todayProvider).valueOrNull;
    if (answer == null) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(bottom: mvBlockGap),
      child: SellerToday(answer: answer, title: context.mv('mv.today.explore')),
    );
  }
}

/// "What do you want made?": the tile chooses which price the cards show and what the hint
/// and "Lowest price" are about; it hides nobody. A commission starts from a listing.
class _FormatTiles extends ConsumerStatefulWidget {
  const _FormatTiles({
    required this.prices,
    required this.shown,
    required this.niche,
    required this.onPick,
  });

  /// The lowest price of each format, over all creators.
  final Map<String, int>? prices;
  final String shown;
  final String? niche;
  final ValueChanged<String> onPick;

  @override
  ConsumerState<_FormatTiles> createState() => _FormatTilesState();
}

class _FormatTilesState extends ConsumerState<_FormatTiles> {
  @override
  Widget build(BuildContext context) {
    final range = ref
        .watch(
          priceRangeProvider((
            format: widget.shown,
            platform: null,
            handle: null,
            niche: widget.niche,
          )),
        )
        .valueOrNull;
    final prices = widget.prices;
    final tiles = <Widget>[
      for (final format in tileFormats)
        _FormatTile(
          key: ValueKey<String>('format-$format'),
          format: format,
          sub: prices == null
              ? null
              : prices[format] == null
              ? context.mv('mv.x.noOne')
              : context.mv('mv.x.from', <String, Object?>{
                  'price': context.taka(prices[format]!),
                }),
          on: widget.shown == format,
          onTap: () => widget.onPick(format),
        ),
      _FormatTile(
        key: const ValueKey<String>('format-$commissionOnly'),
        format: commissionOnly,
        sub: context.mv('mv.x.commission'),
        on: false,
        onTap: opens(context, () => const PostListingScreen()),
      ),
    ];
    return MvColumn(
      key: const ValueKey<String>('format-tiles'),
      gap: 10,
      children: <Widget>[
        MvHead(context.mv('mv.x.make')),
        for (var i = 0; i < tiles.length; i += 2)
          MvEqualRow(
            gap: 10,
            children: <Widget>[
              ...tiles.skip(i).take(2),
              if (i + 1 == tiles.length) const SizedBox.shrink(),
            ],
          ),
        MvNote(
          range?.lowPaisa != null && range?.highPaisa != null
              ? context.mv('mv.x.range', <String, Object?>{
                  'format': context.format(widget.shown),
                  'low': context.taka(range!.lowPaisa!),
                  'high': context.taka(range.highPaisa!),
                })
              : context.mv('mv.x.fee'),
        ),
        // Fees P1: "Where your ad appears", closed until asked for.
        const AdPlacementGuide(),
      ],
    );
  }
}

class _FormatTile extends StatelessWidget {
  const _FormatTile({
    required this.format,
    required this.sub,
    required this.on,
    required this.onTap,
    super.key,
  });

  final String format;
  final String? sub;
  final bool on;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final side = MvSideScope.of(context);
    return Semantics(
      button: true,
      selected: on,
      child: Material(
        color: on ? side.soft : Colors.white,
        shape: RoundedRectangleBorder(
          borderRadius: const BorderRadius.all(Radius.circular(12)),
          side: BorderSide(
            color: on ? side.main : const Color(0xFFDCE3EA),
            width: on ? 2 : 1,
          ),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.all(10),
            child: Row(
              children: <Widget>[
                DecoratedBox(
                  decoration: BoxDecoration(
                    color: on ? side.main : EcomsbdColors.cell,
                    borderRadius: const BorderRadius.all(Radius.circular(9)),
                  ),
                  child: SizedBox.square(
                    dimension: 36,
                    child: Icon(
                      formatIcon(format),
                      size: 21,
                      color: on ? side.onMain : EcomsbdColors.ink,
                    ),
                  ),
                ),
                const SizedBox(width: 9),
                Expanded(
                  child: Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(
                        context.format(format),
                        style: mvStrong.copyWith(fontSize: 14),
                      ),
                      if (sub != null)
                        Text(sub!, style: mvSoft.copyWith(fontSize: 12.5)),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Niche chips, "Filters" and the order of the cards.
class _ChipsAndSort extends StatelessWidget {
  const _ChipsAndSort({
    required this.niches,
    required this.search,
    required this.advanced,
    required this.onChange,
  });

  final List<String> niches;
  final CreatorSearch search;
  final bool advanced;
  final ValueChanged<CreatorSearch> onChange;

  @override
  Widget build(BuildContext context) {
    final picked = search.niche;
    // A niche picked in the filters has its chip too, so it is seen and can be taken off.
    final all = <String>[
      if (picked != null && !niches.contains(picked)) picked,
      ...niches,
    ];
    return MvColumn(
      gap: 10,
      children: <Widget>[
        MvRail(
          gap: 8,
          children: <Widget>[
            MvChip(
              context.mv('mv.x.all'),
              key: const ValueKey<String>('niche-all'),
              on: picked == null,
              onTap: () => onChange(search.copyWith(niche: () => null)),
            ),
            for (final niche in all)
              MvChip(
                context.niche(niche),
                key: ValueKey<String>('niche-$niche'),
                on: niche == picked,
                onTap: () => onChange(
                  search.copyWith(niche: () => niche == picked ? null : niche),
                ),
              ),
          ],
        ),
        if (MediaQuery.textScalerOf(context).scale(10) > 13) ...<Widget>[
          _sort(context),
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: _filters(context),
          ),
        ] else
          Row(
            children: <Widget>[
              Expanded(child: _sort(context)),
              const SizedBox(width: 8),
              _filters(context),
            ],
          ),
      ],
    );
  }

  Widget _sort(BuildContext context) => DecoratedBox(
    decoration: BoxDecoration(
      color: Colors.white,
      border: Border.all(color: const Color(0xFFCFD8E2)),
      borderRadius: const BorderRadius.all(Radius.circular(10)),
    ),
    child: Padding(
      padding: const EdgeInsets.symmetric(horizontal: 12),
      child: Row(
        children: <Widget>[
          Text('${context.mv('mv.x.sort')}  ', style: mvSoft),
          Expanded(
            child: DropdownButtonHideUnderline(
              child: DropdownButton<String>(
                key: const ValueKey<String>('explore-sort'),
                value: search.sort,
                isExpanded: true,
                style: mvStrong.copyWith(fontSize: 14),
                items: <DropdownMenuItem<String>>[
                  for (final MapEntry(key: sort, value: label)
                      in _sorts.entries)
                    DropdownMenuItem<String>(
                      value: sort,
                      child: Text(
                        context.tr(label),
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                ],
                onChanged: (sort) => onChange(search.copyWith(sort: sort)),
              ),
            ),
          ),
        ],
      ),
    ),
  );

  Widget _filters(BuildContext context) => MvChip(
    context.mv('mv.x.filters'),
    key: const ValueKey<String>('explore-filters'),
    icon: Icons.tune_rounded,
    on: search.narrowed,
    onTap: () => unawaited(_open(context)),
  );

  Future<void> _open(BuildContext context) async {
    final next = await showMvSheet<CreatorSearch>(
      context,
      title: context.mv('mv.x.filters'),
      builder: (_) => _FilterForm(search: search, advanced: advanced),
    );
    if (next != null) onChange(next);
  }
}

/// Every filter of the search; they apply together with "Search".
class _FilterForm extends ConsumerStatefulWidget {
  const _FilterForm({required this.search, required this.advanced});

  final CreatorSearch search;

  /// The plan has the exact filters.
  final bool advanced;

  @override
  ConsumerState<_FilterForm> createState() => _FilterFormState();
}

class _FilterFormState extends ConsumerState<_FilterForm> {
  late final TextEditingController _q = TextEditingController(
    text: widget.search.q,
  );
  late final TextEditingController _followers = _number(
    widget.search.minFollowers,
  );
  late final TextEditingController _views = _number(widget.search.minViews);
  late final TextEditingController _price = _number(widget.search.maxPriceTaka);
  late String? _platform = widget.search.platform;
  late String? _niche = widget.search.niche;
  late String? _format = widget.search.format;
  late bool _verified = widget.search.verified;
  late bool _available = widget.search.available;

  static TextEditingController _number(int? value) =>
      TextEditingController(text: value == null ? '' : '$value');

  @override
  void dispose() {
    for (final field in <TextEditingController>[
      _q,
      _followers,
      _views,
      _price,
    ]) {
      field.dispose();
    }
    super.dispose();
  }

  static int? _value(TextEditingController field) =>
      int.tryParse(normalizeDigits(field.text));

  void _apply() {
    Navigator.of(context).pop(
      CreatorSearch(
        q: _q.text,
        platform: _platform,
        niche: _niche,
        verified: _verified,
        available: _available,
        sort: widget.search.sort,
        minFollowers: _value(_followers),
        minViews: _value(_views),
        maxPriceTaka: _value(_price),
        format: _format,
      ),
    );
  }

  Widget _pick(
    String name,
    String label,
    String? value,
    Map<String, String> options,
    ValueChanged<String?> onPick, {
    String any = 'mv.x.all',
  }) => DropdownButtonFormField<String?>(
    key: ValueKey<String>('filter-$name'),
    initialValue: options.containsKey(value) ? value : null,
    isExpanded: true,
    decoration: InputDecoration(labelText: context.tr(label)),
    items: <DropdownMenuItem<String?>>[
      DropdownMenuItem<String?>(child: Text(context.tr(any))),
      for (final MapEntry(:key, value: text) in options.entries)
        DropdownMenuItem<String?>(
          value: key,
          child: Text(text, overflow: TextOverflow.ellipsis),
        ),
    ],
    onChanged: onPick,
  );

  Widget _digits(String name, String label, TextEditingController field) =>
      TextField(
        key: ValueKey<String>('filter-$name'),
        controller: field,
        keyboardType: TextInputType.number,
        inputFormatters: <TextInputFormatter>[
          // A Bangla keyboard types Bangla digits.
          FilteringTextInputFormatter.allow(RegExp('[0-9০-৯]')),
          LengthLimitingTextInputFormatter(9),
        ],
        decoration: InputDecoration(labelText: context.tr(label)),
      );

  Widget _switch(String name, String label, bool on, ValueChanged<bool> set) =>
      Row(
        children: <Widget>[
          Expanded(child: Text(context.tr(label), style: mvBody)),
          Switch(
            key: ValueKey<String>('filter-$name'),
            value: on,
            onChanged: (value) => setState(() => set(value)),
          ),
        ],
      );

  @override
  Widget build(BuildContext context) {
    final categories =
        ref.watch(marketCategoriesProvider).valueOrNull ??
        const <MarketCategory>[];
    return MvColumn(
      key: const ValueKey<String>('explore-filter-form'),
      children: <Widget>[
        TextField(
          key: const ValueKey<String>('explore-search'),
          controller: _q,
          maxLength: 80,
          textInputAction: TextInputAction.search,
          onSubmitted: (_) => _apply(),
          decoration: InputDecoration(
            labelText: context.tr('hire.ex.search'),
            prefixIcon: const Icon(Icons.search_rounded),
            counterText: '',
          ),
        ),
        _pick(
          'platform',
          'hire.rc.platform',
          _platform,
          <String, String>{for (final p in _platforms) p: platformLabel(p)},
          (value) => setState(() => _platform = value),
          any: 'hire.ex.any',
        ),
        if (categories.isNotEmpty || _niche != null)
          _pick('niche', 'hire.ex.niche', _niche, <String, String>{
            for (final c in categories) c.slug: c.name(bangla: context.bangla),
            if (categories.isEmpty) _niche!: context.niche(_niche!),
          }, (value) => setState(() => _niche = value)),
        if (widget.advanced) ...<Widget>[
          _digits('followers', 'hire.ex.minFollowers', _followers),
          _digits('views', 'hire.ex.minViews', _views),
          _digits('price', 'hire.ex.maxPrice', _price),
          _pick(
            'format',
            'hire.rc.format',
            _format,
            <String, String>{
              for (final f in adFormats.keys) f: context.format(f),
            },
            (value) => setState(() => _format = value),
          ),
        ],
        _switch(
          'verified',
          'hire.ex.verified',
          _verified,
          (on) => _verified = on,
        ),
        _switch(
          'available',
          'hire.ex.available',
          _available,
          (on) => _available = on,
        ),
        MvButton.main(
          context.mv('common.search'),
          key: const ValueKey<String>('filter-apply'),
          onPressed: _apply,
        ),
      ],
    );
  }
}

/// The kinds whose own line says more than the first reason.
const Set<String> _ownLine = <String>{'POST_SOLD', 'LOOKALIKE', 'FOLLOWING'};

/// One matched creator: the card, and behind "Why this, and more" all reasons, follow,
/// message and "Not interested" (with a reason, then Undo).
class _FeedCard extends ConsumerStatefulWidget {
  const _FeedCard({
    required this.item,
    required this.page,
    required this.format,
    required this.compare,
    required this.onOpen,
  });

  final SellerFeedItem item;
  final SellerFeedPage page;
  final String? format;
  final _Comparing compare;
  final VoidCallback onOpen;

  @override
  ConsumerState<_FeedCard> createState() => _FeedCardState();
}

class _FeedCardState extends ConsumerState<_FeedCard> {
  late bool _following = widget.item.following;
  bool _more = false;
  bool _hidden = false;

  Future<bool> _act(Subject subject, String action, {String? reason}) => ref
      .read(creatorActionsProvider.notifier)
      .act(subject, action, reason: reason);

  Future<void> _hide(Subject subject) async {
    final reason = await showMvSheet<String>(
      context,
      title: context.tr('sf.hideTitle'),
      builder: (sheet) => MvColumn(
        gap: 10,
        children: <Widget>[
          for (final reason in sellerHideReasons)
            MvButton(
              sheet.tr('sf.hide.$reason'),
              key: ValueKey<String>('hide-$reason'),
              onPressed: () => Navigator.of(sheet).pop(reason),
            ),
        ],
      ),
    );
    if (reason == null) return;
    if (await _act(subject, 'hide', reason: reason) && mounted) {
      showTop(context);
      setState(() => _hidden = true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final item = widget.item;
    final subject = Subject(
      CreatorModel.fromFeed(item.creator),
      where: FeedPosition(
        surface: widget.page.eventSurface,
        requestId: widget.page.requestId,
        position: item.position,
      ),
      listingId: item.inviteListingId,
      saved: item.saved,
    );
    if (_hidden) {
      return MvPanel(
        children: <Widget>[
          Row(
            children: <Widget>[
              Expanded(child: Text(context.tr('sf.hidden'), style: mvSoft)),
              MvButton(
                context.tr('sf.undo'),
                key: const ValueKey<String>('unhide'),
                onPressed: () async {
                  if (await _act(subject, 'unhide') && mounted) {
                    setState(() => _hidden = false);
                  }
                },
              ),
            ],
          ),
        ],
      );
    }
    final reasons = <({String code, String text})>[
      for (final reason in item.why)
        if (reasonText(reason, context.mv) case final String text
            when text.isNotEmpty)
          (code: '${reason['code']}', text: text),
    ];
    final first = reasons.where((r) => r.code != 'MATCH').firstOrNull?.text;
    return CreatorCard(
      subject,
      format: widget.format,
      quote: true,
      why: first == null || _ownLine.contains(item.kind)
          ? kindLine(item, context.mv)
          : first,
      compare: widget.compare,
      onOpen: widget.onOpen,
      footer: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Semantics(
            expanded: _more,
            child: MvLink(
              context.mv('mv.why'),
              key: const ValueKey<String>('why-this'),
              onPressed: () {
                setState(() => _more = !_more);
                if (_more) widget.onOpen();
              },
            ),
          ),
          if (_more)
            MvColumn(
              gap: 10,
              children: <Widget>[
                MvReasons(<String>[
                  if (item.explore) context.tr('sf.explore'),
                  for (final reason in reasons) reason.text,
                ]),
                MvButtonRow(
                  children: <Widget>[
                    MvButton(
                      context.mv(_following ? 'mv.following' : 'mv.follow'),
                      key: const ValueKey<String>('feed-follow'),
                      pressed: _following,
                      onPressed: () async {
                        final action = _following ? 'unfollow' : 'follow';
                        if (await _act(subject, action) && mounted) {
                          setState(() => _following = !_following);
                        }
                      },
                    ),
                    if (inviteGate(ref) == Gate.open)
                      MvButton(
                        context.mv('mv.message'),
                        onPressed: () => unawaited(
                          openCreatorChat(
                            context,
                            ref,
                            handle: subject.handle,
                            name: subject.creator.firstName,
                          ),
                        ),
                      ),
                  ],
                ),
                MvLink(
                  context.tr('sf.hide'),
                  key: const ValueKey<String>('not-interested'),
                  color: EcomsbdColors.soft,
                  onPressed: () => unawaited(_hide(subject)),
                ),
              ],
            ),
        ],
      ),
    );
  }
}

/// What creators get in one of the shop's categories, from enough shops to name none.
class _Benchmark extends StatelessWidget {
  const _Benchmark(this.item);

  final SellerFeedItem item;

  @override
  Widget build(BuildContext context) {
    final p = item.params;
    int paisa(String key) => (p[key] as num?)?.toInt() ?? 0;
    return MvNote(
      '${context.tr('sf.bench', <String, Object?>{
        'category': context.niche('${p['category'] ?? ''}'), //
        'low': context.taka(paisa('low_paisa')),
        'high': context.taka(paisa('high_paisa')),
      })}\n${context.tr('sf.benchHint', <String, Object?>{'n': p['shops']})}',
    );
  }
}

/// How matching works, who follows the shop, and what is missing in its profile.
class _FeedNotes extends StatelessWidget {
  const _FeedNotes(this.page);

  final SellerFeedPage page;

  @override
  Widget build(BuildContext context) {
    final meter = page.completeness ?? const <String, dynamic>{};
    final done = (meter['done'] as num?)?.toInt() ?? 0;
    final total = (meter['total'] as num?)?.toInt() ?? 0;
    final better = context.tr('sf.better', <String, Object?>{
      'done': done,
      'total': total,
    });
    return MvPanel(
      children: <Widget>[
        if (done < total) ...<Widget>[
          Text(better, style: mvStrong),
          LinearProgressIndicator(value: done / total, semanticsLabel: better),
          Text(
            jsonStrings(
              meter['missing'],
            ).map((field) => context.tr('sf.field.$field')).join(' · '),
            style: mvSoft,
          ),
        ],
        Text(context.tr('sf.rail.how'), style: mvStrong),
        Text(context.tr('sf.rail.howBody'), style: mvSoft),
        if (page.followers > 0)
          Text(
            page.followers == 1
                ? context.tr('sf.followYouOne')
                : context.tr('sf.followYou', <String, Object?>{
                    'n': page.followers,
                  }),
            style: mvBody,
          ),
      ],
    );
  }
}

/// The shop's own lists of creators.
class _Shortlists extends ConsumerStatefulWidget {
  const _Shortlists({required this.lists, required this.compare});

  final List<Shortlist> lists;
  final _Comparing Function(CreatorModel creator) compare;

  @override
  ConsumerState<_Shortlists> createState() => _ShortlistsState();
}

class _ShortlistsState extends ConsumerState<_Shortlists> {
  final TextEditingController _name = TextEditingController();
  String? _at;

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  Future<void> _run(Future<void> Function() work) async {
    try {
      await work();
      ref.invalidate(shortlistsProvider);
    } on Object catch (error) {
      if (mounted) showNotDone(context, error);
    }
  }

  Future<void> _create() => _run(() async {
    final name = _name.text.trim();
    if (name.isEmpty) return;
    final made = await ref
        .read(exploreRepositoryProvider)
        .createShortlist(name);
    if (!mounted) return;
    _name.clear();
    setState(() => _at = made.id);
  });

  @override
  Widget build(BuildContext context) {
    final lists = widget.lists;
    final active =
        lists.where((list) => list.id == _at).firstOrNull ?? lists.firstOrNull;
    Widget remove(String itemId) => MvLink(
      context.mv('mv.l.removeFrom', <String, Object?>{'list': active!.name}),
      onPressed: () => unawaited(
        _run(
          () => ref
              .read(marketV2RepositoryProvider)
              .removeFromList(active.id, itemId),
        ),
      ),
    );
    return MvColumn(
      key: const ValueKey<String>('shortlists'),
      children: <Widget>[
        MvPanel(
          children: <Widget>[
            if (lists.length > 1)
              MvRail(
                gap: 8,
                children: <Widget>[
                  for (final list in lists)
                    MvChip(
                      list.name,
                      on: list.id == active?.id,
                      onTap: () => setState(() => _at = list.id),
                    ),
                ],
              )
            else if (active != null)
              Text(active.name, style: mvStrong),
            TextField(
              key: const ValueKey<String>('list-name'),
              controller: _name,
              maxLength: 80,
              onSubmitted: (_) => unawaited(_create()),
              decoration: InputDecoration(
                labelText: context.mv('hire.ex.newList'),
                counterText: '',
              ),
            ),
            MvButtonRow(
              children: <Widget>[
                if (active != null)
                  MvButton(
                    context.mv('hire.ex.delete'),
                    key: const ValueKey<String>('list-delete'),
                    onPressed: () => unawaited(
                      _run(
                        () => ref
                            .read(marketV2RepositoryProvider)
                            .deleteList(active.id),
                      ),
                    ),
                  ),
                MvButton.main(
                  context.mv('hire.ex.create'),
                  key: const ValueKey<String>('list-create'),
                  onPressed: () => unawaited(_create()),
                ),
              ],
            ),
          ],
        ),
        for (final item in active?.items ?? const <Json>[])
          if (item['creator'] is! Json)
            MvPanel(
              children: <Widget>[
                Text(context.mv('hire.ex.gone'), style: mvSoft),
                remove('${item['id']}'),
              ],
            )
          else
            Builder(
              builder: (context) {
                final creator = CreatorModel.fromExplore(
                  jsonMap(item['creator']),
                );
                return CreatorCard(
                  Subject(creator, saved: true),
                  compare: widget.compare(creator),
                  footer: remove('${item['id']}'),
                );
              },
            ),
      ],
    );
  }
}
