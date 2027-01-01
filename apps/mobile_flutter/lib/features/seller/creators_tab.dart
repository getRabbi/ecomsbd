import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/hire/explore.dart';
import '../../data/market/analytics.dart';
import '../../data/market/discovery.dart' show FeedPosition;
import '../../data/market/market_v2.dart';
import '../../data/market/market_v2_api.dart';
import '../../data/network/features.dart';
import '../../data/network/seller_home.dart';
import '../../data/seller/creators.dart';
import '../creator_studio/discovery_feed.dart'
    show DiscoveryEvents, ImpressionProbe;
import '../hire/hire_page.dart' show showNotDone;
import '../hire/hire_seen.dart';
import '../market_v2/compare.dart';
import '../market_v2/creator_actions.dart';
import '../market_v2/creator_card.dart' show SaveMark;
import '../market_v2/mv_ui.dart';
import '../market_v2/profile_parts.dart' show MvWhenNear;
import '../network/network_widgets.dart' show RequestAccessCard;
import 'creators_more.dart';
import 'find_filters.dart';
import 'home_tab.dart' show onLine;
import 'seller_go.dart';
import 'seller_ui.dart';

/// A goal in words; a format without a tile keeps the rate card's own name.
String goalName(BuildContext context, String goal) =>
    goal == sellGoal || paidGoals.contains(goal)
    ? context.mv('s.find.goal.$goal')
    : context.format(goal);

/// Find creators (`PhoneCreators`): the goal first, then who. Without a filter the matching
/// decides the order of "For you"; with one it is the search over all creators. Looking
/// around needs no approval.
class SellerCreatorsTab extends ConsumerStatefulWidget {
  const SellerCreatorsTab({super.key});

  @override
  ConsumerState<SellerCreatorsTab> createState() => _SellerCreatorsTabState();
}

class _SellerCreatorsTabState extends ConsumerState<SellerCreatorsTab> {
  final TextEditingController _words = TextEditingController();
  String _tab = 'you';
  String? _list;
  CreatorSearch _filters = const CreatorSearch();
  final List<CreatorModel> _picked = <CreatorModel>[];

  /// How many pages of the open search are shown.
  int _pages = 1;

  @override
  void dispose() {
    _words.dispose();
    super.dispose();
  }

  void _find(CreatorSearch filters) => setState(() {
    _filters = filters;
    _pages = 1;
    if (_words.text.trim() != filters.q) _words.text = filters.q;
  });

  void _compare(CreatorModel creator) => setState(() {
    final had = _picked.length;
    _picked.removeWhere((one) => one.handle == creator.handle);
    if (_picked.length == had) _picked.add(creator);
  });

  Future<void> _openFilters(String goal) async {
    final next = await openSheet<({CreatorSearch filters, String goal})>(
      context,
      FindFilters(filters: _filters, goal: goal, tab: _tab),
    );
    if (next == null || !mounted) return;
    ref.read(findGoalProvider.notifier).state = next.goal;
    _find(next.filters);
    if (_tab == 'saved') setState(() => _tab = 'you');
  }

  @override
  Widget build(BuildContext context) {
    final me = ref.watch(authControllerProvider).profile;
    final access = shopAccess(me);
    final hiring = featureOpen(me, 'direct_hire');
    final asked = ref.watch(findGoalProvider);
    // D9: with paid jobs off there is one goal, already chosen.
    final goal = hiring ? asked ?? sellGoal : sellGoal;
    final saved = access.browse ? ref.watch(savedCreatorsProvider) : null;
    final everybody = saved?.valueOrNull;
    final search = findSearch(_filters, goal: goal, tab: _tab);
    // The matched feed needs creator sales open; without it: the search.
    final matching =
        _tab == 'you' && goal == sellGoal && access.deals && _filters.plain;
    final counts = <String, int>{
      'working':
          ref
              .watch(creatorSearchProvider(const CreatorSearch(limit: 1)))
              .valueOrNull
              ?.workingCount ??
          0,
      'saved': everybody == null ? 0 : everySaved(everybody).length,
    };
    final view = FindView(
      goal: goal,
      mayHire: me?.can('hire.manage') ?? false,
      pays: access.deals && goal == sellGoal
          ? <String, int>{
              for (final product
                  in ref.watch(liveProductsProvider).valueOrNull ??
                      const <Json>[])
                '${product['id']}': productPays(product),
            }
          : const <String, int>{},
      kept: <String>{
        for (final list in everybody?.lists ?? const <Shortlist>[])
          ...list.handles,
        for (final row in everybody?.saved ?? const <Json>[])
          '${row['handle']}',
      },
      picked: <String>{for (final one in _picked) one.handle},
      onCompare: _compare,
    );
    final on = filtersOn(_filters);

    return Column(
      children: <Widget>[
        Expanded(
          child: SellerTabBody(
            key: const ValueKey<String>('seller-creators'),
            onRefresh: () async {
              ref
                ..invalidate(creatorSearchProvider)
                ..invalidate(savedCreatorsProvider)
                ..invalidate(liveProductsProvider)
                ..invalidate(todayProvider);
              setState(() => _pages = 1);
              await ref.read(savedCreatorsProvider.future);
            },
            top: !access.browse
                ? null
                : SlTabs(
                    at: _tab,
                    onTap: (tab) => setState(() {
                      _tab = tab;
                      _pages = 1;
                      _list = null;
                    }),
                    tabs: <(String, String)>[
                      for (final tab in findTabs)
                        (
                          tab,
                          '${context.mv('s.find.tab.$tab')}'
                              '${(counts[tab] ?? 0) > 0 ? ' (${context.digits(counts[tab])})' : ''}',
                        ),
                    ],
                  ),
            children: !access.browse
                ? const <Widget>[RequestAccessCard()]
                : <Widget>[
                    Semantics(
                      label: context.mv('s.find.goals'),
                      container: true,
                      child: Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: <Widget>[
                          for (final one in <String>[
                            sellGoal,
                            if (hiring) ...paidGoals,
                            if (goal != sellGoal && !paidGoals.contains(goal))
                              goal,
                          ])
                            SlChip(
                              goalName(context, one),
                              key: ValueKey<String>('goal-$one'),
                              on: one == goal,
                              onTap: () {
                                ref.read(findGoalProvider.notifier).state = one;
                                // An order by price needs a price.
                                if (!sortsFor(one).contains(_filters.sort)) {
                                  _find(_filters.copyWith(sort: 'recommended'));
                                } else {
                                  setState(() => _pages = 1);
                                }
                              },
                            ),
                        ],
                      ),
                    ),
                    if (_tab != 'saved')
                      Row(
                        children: <Widget>[
                          Expanded(
                            child: Semantics(
                              label: context.mv('hire.ex.search'),
                              child: TextField(
                                key: const ValueKey<String>('find-words'),
                                controller: _words,
                                maxLength: 80,
                                textInputAction: TextInputAction.search,
                                style: slText.copyWith(fontSize: 16),
                                decoration:
                                    slInput(
                                      example: context.mv('s.find.search'),
                                    ).copyWith(
                                      suffixIcon: _filters.q.isEmpty
                                          ? null
                                          : IconButton(
                                              tooltip: context.mv(
                                                's.find.unsearch',
                                                <String, Object?>{
                                                  'q': _filters.q,
                                                },
                                              ),
                                              icon: const Icon(
                                                Icons.close_rounded,
                                              ),
                                              onPressed: () => _find(
                                                withWords(_filters, ''),
                                              ),
                                            ),
                                    ),
                                onSubmitted: (words) =>
                                    _find(withWords(_filters, words.trim())),
                              ),
                            ),
                          ),
                          const SizedBox(width: 10),
                          SlButton(
                            '${context.mv('s.find.filter')}${on > 0 ? ' (${context.digits(on)})' : ''}',
                            key: const ValueKey<String>('find-filters'),
                            onPressed: () => unawaited(_openFilters(goal)),
                          ),
                        ],
                      ),
                    if (_tab == 'saved')
                      SavedList(
                        saved: saved!,
                        listId: _list,
                        onList: (id) => setState(() => _list = id),
                        view: view,
                      )
                    else if (matching)
                      MatchedList(view: view)
                    else
                      FoundList(
                        key: ValueKey<CreatorSearch>(search),
                        search: search,
                        tab: _tab,
                        pages: _pages,
                        onMore: () => setState(() => _pages++),
                        onClear: () =>
                            _find(CreatorSearch(sort: _filters.sort)),
                        filtered: _filters.narrowed || _filters.niche != null,
                        view: view,
                      ),
                    MoreWays(deals: access.deals, goal: goal),
                  ],
          ),
        ),
        if (_picked.isNotEmpty)
          Padding(
            padding: const EdgeInsets.fromLTRB(10, 4, 10, 8),
            child: CompareTray(
              picked: _picked,
              format: goal == sellGoal ? null : goal,
              onClear: () => setState(_picked.clear),
            ),
          ),
      ],
    );
  }
}

/// What the page knows and every card needs.
@immutable
class FindView {
  const FindView({
    required this.goal,
    required this.mayHire,
    required this.pays,
    required this.kept,
    required this.picked,
    required this.onCompare,
  });

  /// `sell` or the format of the paid goal (D8).
  final String goal;
  final bool mayHire;

  /// What a creator gets for one delivered order, by the shop's product.
  final Map<String, int> pays;
  final Set<String> kept;
  final Set<String> picked;
  final ValueChanged<CreatorModel> onCompare;

  bool get paid => goal != sellGoal;
  bool get full => picked.length >= phoneCompare;
}

/// Cards on their way, as tall as they are.
class CardsWait extends StatelessWidget {
  const CardsWait({super.key});

  @override
  Widget build(BuildContext context) => const MvColumn(
    gap: slGap,
    children: <Widget>[MvWait(height: 356), MvWait(height: 356)],
  );
}

/// A card further down is built, and its photo asked for, when it comes near (M8).
class NearCard extends StatelessWidget {
  const NearCard(this.at, {required this.child, super.key});

  final int at;
  final Widget child;

  @override
  Widget build(BuildContext context) =>
      at < 3 ? child : MvWhenNear(height: 356, child: child);
}

/// Several cards, and the price of the goal with the fee in it asked once for all of them.
class FindCards extends ConsumerWidget {
  const FindCards({
    required this.items,
    required this.view,
    required this.card,
    super.key,
  });

  final List<FoundCreator> items;
  final FindView view;
  final Widget Function(FoundCreator found, Map<int, int>? totals) card;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final answer = ref.watch(
      creatorTotalsProvider(
        amountsOf(<CreatorModel>[
          for (final item in items) item.creator,
        ], view.goal),
      ),
    );
    final totals =
        answer.valueOrNull ?? (answer.hasError ? const <int, int>{} : null);
    return MvColumn(
      gap: slGap,
      children: <Widget>[
        for (final (i, item) in items.indexed)
          NearCard(i, child: card(item, totals)),
      ],
    );
  }
}

/// The sentence under the numbers: what they did for the shop, else what they make.
String? aboutCreator(BuildContext context, FoundCreator found) {
  final together = found.together;
  if (together != null && together.delivered > 0) {
    return context.mv('s.find.brought', <String, Object?>{
      'n': context.digits(together.delivered),
      'days': context.digits(together.days),
    });
  }
  final what = found.creator.niches.take(2).map(context.niche).join(', ');
  return what.isEmpty
      ? null
      : context.mv('s.find.about', <String, Object?>{'what': what});
}

/// Measured only (D10): "New" until ten finished orders or three jobs; unknown views are
/// not named.
List<(String, String)> creatorFacts(
  BuildContext context,
  CreatorModel creator,
) {
  String share(int? bps) =>
      bps == null ? context.mv('s.find.new') : context.percent(bps);
  return <(String, String)>[
    if (creator.views case final int views when views > 0)
      (context.mv('s.home.views'), context.short(views)),
    (context.mv('s.find.arrive'), share(creator.arriveBps)),
    (context.mv('s.home.onTime'), share(creator.onTimeBps)),
  ];
}

/// One creator: the photo, the numbers, the price of the goal, one button.
class FindCard extends ConsumerWidget {
  const FindCard({
    required this.subject,
    required this.view,
    required this.totals,
    this.tag,
    this.why,
    this.onOpen,
    this.footer,
    super.key,
  });

  final Subject subject;
  final FindView view;

  /// What the shop pays in all, by the creator's price; `null`: on its way.
  final Map<int, int>? totals;
  final String? tag;
  final String? why;
  final VoidCallback? onOpen;
  final Widget? footer;

  ({String? big, String small}) _sum(BuildContext context) {
    final creator = subject.creator;
    if (!view.paid) {
      // The match's product; without one, the shop's only one.
      final pays =
          view.pays[subject.listingId] ??
          (view.pays.length == 1 ? view.pays.values.first : null);
      return pays != null && pays > 0
          ? (big: context.taka(pays), small: context.mv('s.find.each'))
          : (
              big: context.mv('s.find.commission'),
              small: context.mv('s.find.onlyDelivered'),
            );
    }
    if (!creator.hireOpen) {
      return (big: null, small: context.mv('s.find.notOpen'));
    }
    final price = creator.prices[view.goal];
    final total = price == null ? null : totals?[price];
    if (total != null) {
      return (big: context.taka(total), small: context.mv('s.find.feeIn'));
    }
    return (
      big: null,
      small: price != null && totals == null
          ? ''
          : context.mv('s.find.askPrice'),
    );
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final creator = subject.creator;
    final problem = ref.watch(creatorActionsProvider).problems[creator.handle];
    final sum = _sum(context);
    final hire = creator.hireOpen && view.mayHire;
    void open() {
      onOpen?.call();
      openCreator(context, creator.handle, goal: view.goal);
    }

    return Material(
      key: ValueKey<String>('creator-${creator.handle}'),
      color: Colors.white,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.all(Radius.circular(16)),
        side: BorderSide(color: slLine),
      ),
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          SizedBox(
            height: 170,
            child: Stack(
              fit: StackFit.expand,
              children: <Widget>[
                Semantics(
                  button: true,
                  label: creator.name,
                  child: GestureDetector(
                    onTap: open,
                    child: MvPhoto(
                      name: creator.name,
                      url: creator.photo,
                      niche: creator.niches.firstOrNull,
                    ),
                  ),
                ),
                if (tag != null)
                  Align(
                    alignment: AlignmentDirectional.topStart,
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(12, 12, 64, 0),
                      child: DecoratedBox(
                        decoration: BoxDecoration(
                          color: Colors.white,
                          borderRadius: BorderRadius.circular(8),
                        ),
                        child: Padding(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 11,
                            vertical: 4,
                          ),
                          child: Text(
                            tag!,
                            style: slStrong.copyWith(fontSize: 14),
                          ),
                        ),
                      ),
                    ),
                  ),
                Align(
                  alignment: AlignmentDirectional.topEnd,
                  child: Padding(
                    padding: const EdgeInsets.all(8),
                    child: SaveMark(subject),
                  ),
                ),
              ],
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 12, 14, 14),
            child: MvColumn(
              gap: 8,
              children: <Widget>[
                InkWell(
                  onTap: open,
                  child: MvColumn(
                    gap: 1,
                    children: <Widget>[
                      Text(creator.name, style: slTitle),
                      if (onLine(context, creator) case final String line
                          when line.isNotEmpty)
                        Text(line, style: slText.copyWith(color: slSoft)),
                    ],
                  ),
                ),
                Wrap(
                  alignment: WrapAlignment.spaceBetween,
                  spacing: 12,
                  runSpacing: 4,
                  children: <Widget>[
                    for (final (label, value) in creatorFacts(context, creator))
                      Text.rich(
                        TextSpan(
                          children: <InlineSpan>[
                            TextSpan(text: '$label '),
                            TextSpan(
                              text: value,
                              style: slStrong.copyWith(fontSize: 14),
                            ),
                          ],
                        ),
                        style: slHint.copyWith(fontSize: 14),
                      ),
                  ],
                ),
                if (why != null) Text(why!, style: slHint),
                if (problem != null) MvError(problem),
                Row(
                  children: <Widget>[
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          if (sum.big != null)
                            Text(
                              sum.big!,
                              style: slStrong.copyWith(fontSize: 20),
                            ),
                          Text(sum.small, style: slHint),
                        ],
                      ),
                    ),
                    const SizedBox(width: 10),
                    if (view.paid)
                      SlButton.main(
                        context.mv(hire ? 's.find.hire' : 's.home.profile'),
                        key: ValueKey<String>('open-${creator.handle}'),
                        onPressed: open,
                      )
                    else
                      InviteButton(subject),
                  ],
                ),
                Semantics(
                  label: context.mv('mv.x.compareName', <String, Object?>{
                    'name': creator.name,
                  }),
                  child: SlCheck(
                    context.mv('mv.x.compare'),
                    on: view.picked.contains(creator.handle),
                    onChanged:
                        view.full && !view.picked.contains(creator.handle)
                        ? null
                        : (_) => view.onCompare(creator),
                  ),
                ),
                ?footer,
              ],
            ),
          ),
        ],
      ),
    );
  }
}

// ----------------------------------------------------------------- the lists ---

/// What the search found, a page under the other.
class FoundList extends ConsumerWidget {
  const FoundList({
    required this.search,
    required this.tab,
    required this.pages,
    required this.onMore,
    required this.onClear,
    required this.filtered,
    required this.view,
    this.skip = const <String>{},
    super.key,
  });

  final CreatorSearch search;
  final String tab;
  final int pages;
  final VoidCallback onMore;
  final VoidCallback onClear;
  final bool filtered;
  final FindView view;

  /// Already shown above.
  final Set<String> skip;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final items = <Widget>[];
    ExplorePage? last;
    var shown = 0;
    int? offset = 0;
    for (var i = 0; i < pages && offset != null; i++) {
      final key = search.copyWith(offset: offset);
      final answer = ref.watch(creatorSearchProvider(key));
      final page = answer.valueOrNull;
      if (page == null) {
        items.add(
          answer.hasError
              ? MvError(
                  answer.error!,
                  onRetry: () => ref.invalidate(creatorSearchProvider(key)),
                )
              : const CardsWait(),
        );
        last = null;
        break;
      }
      last = page;
      offset = page.nextOffset;
      final found = <FoundCreator>[
        for (final one in page.found)
          if (!skip.contains(one.creator.handle)) one,
      ];
      shown += found.length;
      items.add(
        FindCards(
          items: found,
          view: view,
          card: (one, totals) => HireSeen(
            surface: 'explore',
            id: one.creator.handle,
            child: FindCard(
              subject: Subject(
                one.creator,
                saved: view.kept.contains(one.creator.handle),
              ),
              view: view,
              totals: totals,
              tag: one.tag == null ? null : context.mv(one.tag!),
              why: aboutCreator(context, one),
              onOpen: () => ref
                  .read(hireEventsProvider)
                  .hireOpened('explore', one.creator.handle),
            ),
          ),
        ),
      );
    }
    if (last != null && shown == 0 && offset == null) {
      return skip.isNotEmpty ? const SizedBox.shrink() : _nobody(context, ref);
    }
    return MvColumn(
      gap: slGap,
      children: <Widget>[
        if (skip.isNotEmpty && shown > 0)
          Text(context.mv('s.find.everyone'), style: slTitle)
        else if (last != null)
          Text(
            context.mv('s.find.n', <String, Object?>{
              'n': last.total,
              'count': context.digits(last.total),
            }),
            style: slHint,
          ),
        ...items,
        if (last != null && offset != null)
          SlButton(
            context.mv('s.find.more'),
            key: const ValueKey<String>('find-more'),
            onPressed: onMore,
          ),
      ],
    );
  }

  /// Zero results are real: a filter that fits nobody, a tab that is still empty, or a
  /// network that is starting.
  Widget _nobody(BuildContext context, WidgetRef ref) {
    if (filtered) {
      return SlCard(
        key: const ValueKey<String>('find-none'),
        children: <Widget>[
          SlNothing(
            context.mv('empty.noMatch'),
            action: SlButton(context.mv('empty.clear'), onPressed: onClear),
          ),
        ],
      );
    }
    final (title, hint) = switch (tab) {
      'working' => ('s.find.none.working', 's.find.none.workingHint'),
      'new' => ('s.find.none.new', 's.find.none.newHint'),
      _ when view.paid => ('s.find.none.goal', 's.find.none.goalHint'),
      _ => ('empty.joining', 'empty.joiningBody'),
    };
    return SlCard(
      key: const ValueKey<String>('find-none'),
      children: <Widget>[
        SlNothing(
          context.mv(title),
          hint: context.mv(hint),
          action: tab == 'you' && !view.paid
              ? SlButton(
                  context.mv('s.find.invite'),
                  onPressed: () => unawaited(copyInviteLink(context, ref)),
                )
              : null,
        ),
      ],
    );
  }
}

/// "Saved": everybody, or one of the shop's own lists.
class SavedList extends ConsumerStatefulWidget {
  const SavedList({
    required this.saved,
    required this.listId,
    required this.onList,
    required this.view,
    super.key,
  });

  final AsyncValue<SavedCreators> saved;
  final String? listId;
  final ValueChanged<String?> onList;
  final FindView view;

  @override
  ConsumerState<SavedList> createState() => _SavedListState();
}

class _SavedListState extends ConsumerState<SavedList> {
  Future<void> _run(Future<void> Function() work) async {
    try {
      await work();
      ref.invalidate(savedCreatorsProvider);
    } on Object catch (error) {
      if (mounted) showNotDone(context, error);
    }
  }

  Future<void> _create() async {
    final name = await openSheet<String>(context, const _NewList());
    if (name == null || !mounted) return;
    await _run(() async {
      final made = await ref
          .read(exploreRepositoryProvider)
          .createShortlist(name);
      if (mounted) widget.onList(made.id);
    });
  }

  Future<void> _delete(Shortlist list) async {
    final yes = await askSeller<bool>(
      context,
      title: context.mv('mv.l.deleteTitle', <String, Object?>{
        'list': list.name,
      }),
      builder: (sheet) => MvColumn(
        gap: 10,
        children: <Widget>[
          Text(
            list.items.isEmpty
                ? sheet.mv('mv.l.deleteEmpty')
                : sheet.mv('mv.l.deleteBody', <String, Object?>{
                    'n': sheet.digits(list.items.length),
                  }),
            style: slText,
          ),
          SlButton.main(
            sheet.mv('hire.ex.delete'),
            onPressed: () => Navigator.of(sheet).pop(true),
          ),
          SlButton(
            sheet.mv('mv.cancel'),
            onPressed: () => Navigator.of(sheet).pop(false),
          ),
        ],
      ),
    );
    if (yes != true || !mounted) return;
    widget.onList(null);
    await _run(() => ref.read(marketV2RepositoryProvider).deleteList(list.id));
  }

  @override
  Widget build(BuildContext context) {
    final saved = widget.saved.valueOrNull;
    if (saved == null) {
      return widget.saved.hasError
          ? MvError(
              widget.saved.error!,
              onRetry: () => ref.invalidate(savedCreatorsProvider),
            )
          : const CardsWait();
    }
    final active = saved.lists
        .where((list) => list.id == widget.listId)
        .firstOrNull;
    final gone = <Json>[
      for (final item in active?.items ?? const <Json>[])
        if (item['creator'] is! Json) item,
    ];
    final kept = active == null
        ? everySaved(saved)
        : <FoundCreator>[
            for (final item in active.items)
              if (item['creator'] is Json)
                FoundCreator.fromExplore(item['creator'] as Json),
          ];
    Widget remove(String itemId) => SlLink(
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
      key: const ValueKey<String>('find-saved'),
      gap: slGap,
      children: <Widget>[
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: <Widget>[
            SlChip(
              context.mv('mv.x.all'),
              on: active == null,
              onTap: () => widget.onList(null),
            ),
            for (final list in saved.lists)
              SlChip(
                '${list.name} (${context.digits(list.items.length)})',
                on: list.id == active?.id,
                onTap: () => widget.onList(list.id),
              ),
            SlChip(
              context.mv('s.find.newList'),
              key: const ValueKey<String>('list-new'),
              on: false,
              onTap: () => unawaited(_create()),
            ),
          ],
        ),
        if (kept.isEmpty && gone.isEmpty)
          SlCard(
            children: <Widget>[
              SlNothing(
                context.mv(
                  active == null ? 's.find.none.saved' : 's.find.none.list',
                ),
                hint: context.mv('s.find.none.savedHint'),
              ),
            ],
          )
        else
          FindCards(
            items: kept,
            view: widget.view,
            card: (one, totals) {
              final item = active?.itemOf(one.creator.handle);
              return FindCard(
                subject: Subject(one.creator, saved: true),
                view: widget.view,
                totals: totals,
                tag: one.tag == null ? null : context.mv(one.tag!),
                why: aboutCreator(context, one),
                footer: item == null ? null : remove('${item['id']}'),
              );
            },
          ),
        for (final item in gone)
          SlCard(
            children: <Widget>[
              Text(context.mv('hire.ex.gone'), style: slHint),
              remove('${item['id']}'),
            ],
          ),
        if (active != null)
          SlLink(
            context.mv('hire.ex.delete'),
            key: const ValueKey<String>('list-delete'),
            onPressed: () => unawaited(_delete(active)),
          ),
      ],
    );
  }
}

class _NewList extends StatefulWidget {
  const _NewList();

  @override
  State<_NewList> createState() => _NewListState();
}

class _NewListState extends State<_NewList> {
  final TextEditingController _name = TextEditingController();

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => SlSheet(
    title: context.mv('hire.ex.newList'),
    foot: SlButton.main(
      context.mv('hire.ex.create'),
      key: const ValueKey<String>('list-create'),
      big: true,
      onPressed: _name.text.trim().isEmpty
          ? null
          : () => Navigator.of(context).pop(_name.text.trim()),
    ),
    children: <Widget>[
      SlField(
        key: const ValueKey<String>('list-name'),
        controller: _name,
        maxLength: 80,
        onChanged: (_) => setState(() {}),
      ),
    ],
  );
}

/// Copies the shop's invite link and says so.
Future<void> copyInviteLink(BuildContext context, WidgetRef ref) async {
  try {
    final url = await ref.read(sellerNetworkRepositoryProvider).inviteLink();
    await Clipboard.setData(ClipboardData(text: url));
    if (context.mounted) mvToast(context, context.mv('mv.h.copied'));
  } on Object catch (error) {
    if (context.mounted) showNotDone(context, error);
  }
}

// --------------------------------------------------------------- the matching ---

/// A matched creator was seen or opened, and where in the feed.
Json sellerEvent(String type, SellerFeedItem item, SellerFeedPage page) =>
    <String, dynamic>{
      'type': type,
      'creator_tenant_id': item.creatorId,
      'surface': page.eventSurface,
      'request_id': page.requestId,
      'position': item.position,
    };

/// "For you": picked for the shop, then everyone else.
class MatchedList extends ConsumerStatefulWidget {
  const MatchedList({required this.view, super.key});

  final FindView view;

  @override
  ConsumerState<MatchedList> createState() => _MatchedListState();
}

class _MatchedListState extends ConsumerState<MatchedList> {
  late final DiscoveryEvents _events = DiscoveryEvents.to(
    ref.read(analyticsRepositoryProvider).sellerEvents,
  );
  bool _tracked = false;
  final List<SellerFeedPage> _pages = <SellerFeedPage>[];
  Object? _error;
  bool _loading = true;
  int _more = 1;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void dispose() {
    if (_tracked) _events.dispose();
    super.dispose();
  }

  void _track(Json event) {
    _tracked = true;
    _events.track(event);
  }

  Future<void> _load() async {
    if (_pages.isNotEmpty || _error != null) {
      setState(() {
        _loading = true;
        _error = null;
      });
    }
    try {
      final page = await ref
          .read(analyticsRepositoryProvider)
          .sellerFeed('for_you', cursor: _pages.lastOrNull?.nextCursor);
      if (mounted) setState(() => _pages.add(page));
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final rows = <({SellerFeedItem item, SellerFeedPage page})>[
      for (final page in _pages)
        for (final item in page.items) (item: item, page: page),
    ];
    final creators = rows.where((row) => row.item.creator.isNotEmpty).toList();
    final last = _pages.lastOrNull;
    final done = !_loading && last != null && last.nextCursor == null;
    return MvColumn(
      key: const ValueKey<String>('find-matched'),
      gap: slGap,
      children: <Widget>[
        for (final (i, (:item, :page)) in creators.indexed)
          NearCard(
            i,
            key: ValueKey<String>('${page.requestId}:${item.creatorId}'),
            child: ImpressionProbe(
              onSeen: () {
                if (_events.seenOnce(page.requestId, item.creatorId)) {
                  _track(sellerEvent('impression', item, page));
                }
              },
              child: _MatchedCard(
                item: item,
                page: page,
                view: widget.view,
                onOpen: () => _track(sellerEvent('open', item, page)),
              ),
            ),
          ),
        if (_error != null)
          MvError(_error!, onRetry: () => unawaited(_load()))
        else if (_loading)
          const CardsWait()
        else if (last?.nextCursor != null)
          SlButton(
            context.mv('s.find.more'),
            key: const ValueKey<String>('feed-more'),
            onPressed: () => unawaited(_load()),
          ),
        for (final (:item, page: _) in rows)
          if (item.kind == 'BENCHMARK') _Benchmark(item),
        if (done || _error != null)
          FoundList(
            search: const CreatorSearch(),
            tab: 'you',
            pages: _more,
            onMore: () => setState(() => _more++),
            onClear: () {},
            filtered: false,
            view: widget.view,
            skip: <String>{
              for (final (:item, page: _) in creators) item.handle,
            },
          ),
        if (_pages.firstOrNull case final SellerFeedPage first)
          _MatchNotes(first),
      ],
    );
  }
}

/// These say why themselves, also when a reason has words.
const Set<String> _ownLine = <String>{'POST_SOLD', 'LOOKALIKE', 'FOLLOWING'};

/// One matched creator: the card, and behind "Why this, and more" all reasons, follow,
/// message and "Not interested" (with a reason, then Undo).
class _MatchedCard extends ConsumerStatefulWidget {
  const _MatchedCard({
    required this.item,
    required this.page,
    required this.view,
    required this.onOpen,
  });

  final SellerFeedItem item;
  final SellerFeedPage page;
  final FindView view;
  final VoidCallback onOpen;

  @override
  ConsumerState<_MatchedCard> createState() => _MatchedCardState();
}

class _MatchedCardState extends ConsumerState<_MatchedCard> {
  late bool _following = widget.item.following;
  bool _more = false;
  bool _hidden = false;

  Future<bool> _act(Subject subject, String action, {String? reason}) => ref
      .read(creatorActionsProvider.notifier)
      .act(subject, action, reason: reason);

  Future<void> _hide(Subject subject) async {
    final reason = await askSeller<String>(
      context,
      title: context.mv('sf.hideTitle'),
      builder: (sheet) => MvColumn(
        gap: 10,
        children: <Widget>[
          for (final reason in sellerHideReasons)
            SlButton(
              sheet.mv('sf.hide.$reason'),
              key: ValueKey<String>('hide-$reason'),
              onPressed: () => Navigator.of(sheet).pop(reason),
            ),
        ],
      ),
    );
    if (reason == null) return;
    if (await _act(subject, 'hide', reason: reason) && mounted) {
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
      saved: item.saved || widget.view.kept.contains(item.handle),
    );
    if (_hidden) {
      return SlCard(
        children: <Widget>[
          SlLine(
            title: context.mv('sf.hidden'),
            action: SlButton(
              context.mv('sf.undo'),
              key: const ValueKey<String>('unhide'),
              onPressed: () async {
                if (await _act(subject, 'unhide') && mounted) {
                  setState(() => _hidden = false);
                }
              },
            ),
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
    return FindCard(
      subject: subject,
      view: widget.view,
      totals: const <int, int>{},
      tag: item.position == 1
          ? context.mv('mv.x.sort.match')
          : item.kind == 'NEW'
          ? context.mv('s.home.newHere')
          : _following
          ? context.mv('sf.following')
          : null,
      why: first == null || _ownLine.contains(item.kind)
          ? kindLine(item, context.mv)
          : first,
      onOpen: widget.onOpen,
      footer: MvColumn(
        gap: 10,
        children: <Widget>[
          Semantics(
            expanded: _more,
            child: SlLink(
              context.mv('mv.why'),
              key: const ValueKey<String>('why-this'),
              onPressed: () {
                setState(() => _more = !_more);
                if (_more) widget.onOpen();
              },
            ),
          ),
          if (_more) ...<Widget>[
            MvReasons(<String>[
              if (item.explore) context.mv('sf.explore'),
              for (final reason in reasons) reason.text,
            ]),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: <Widget>[
                SlButton(
                  context.mv(_following ? 'sf.following' : 'sf.follow'),
                  key: const ValueKey<String>('feed-follow'),
                  onPressed: () async {
                    final action = _following ? 'unfollow' : 'follow';
                    if (await _act(subject, action) && mounted) {
                      setState(() => _following = !_following);
                    }
                  },
                ),
                if (inviteGate(ref) == Gate.open)
                  SlButton(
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
            SlLink(
              context.mv('sf.hide'),
              key: const ValueKey<String>('not-interested'),
              onPressed: () => unawaited(_hide(subject)),
            ),
          ],
        ],
      ),
    );
  }
}

class _Benchmark extends StatelessWidget {
  const _Benchmark(this.item);

  final SellerFeedItem item;

  @override
  Widget build(BuildContext context) {
    final p = item.params;
    int paisa(String key) => (p[key] as num?)?.toInt() ?? 0;
    return SlNote(
      '${context.mv('sf.bench', <String, Object?>{
        'category': context.niche('${p['category'] ?? ''}'), //
        'low': context.taka(paisa('low_paisa')),
        'high': context.taka(paisa('high_paisa')),
      })}\n${context.mv('sf.benchHint', <String, Object?>{'n': p['shops']})}',
    );
  }
}

/// How matching works, who follows the shop, and what is missing in its profile.
class _MatchNotes extends StatelessWidget {
  const _MatchNotes(this.page);

  final SellerFeedPage page;

  @override
  Widget build(BuildContext context) {
    final meter = page.completeness ?? const <String, dynamic>{};
    final done = (meter['done'] as num?)?.toInt() ?? 0;
    final total = (meter['total'] as num?)?.toInt() ?? 0;
    return SlCard(
      title: context.mv('sf.rail.how'),
      children: <Widget>[
        Text(context.mv('sf.rail.howBody'), style: slText),
        if (page.followers > 0)
          Text(
            page.followers == 1
                ? context.mv('sf.followYouOne')
                : context.mv('sf.followYou', <String, Object?>{
                    'n': page.followers,
                  }),
            style: slText,
          ),
        if (done < total)
          SlLine(
            title: context.mv('sf.better', <String, Object?>{
              'done': done,
              'total': total,
            }),
            sub: jsonStrings(
              meter['missing'],
            ).map((field) => context.mv('sf.field.$field')).join(', '),
            action: SlButton(
              context.mv('sf.fill'),
              onPressed: () => openShop(context),
            ),
          ),
      ],
    );
  }
}
