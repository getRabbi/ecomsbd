import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../app/providers.dart';
import '../../core/api/api_error.dart';
import '../../data/analytics/analytics_providers.dart' show homeMetricsProvider;
import '../../data/hire/explore.dart' show shortlistsProvider;
import '../../data/market/analytics.dart';
import '../../data/market/discovery.dart';
import '../../data/market/listings.dart' show earnFromTerms;
import '../../data/market/market_v2.dart';
import '../../data/market/market_v2_api.dart';
import '../../data/market/trust.dart' show reviewCountProvider;
import '../../data/network/seller_home.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../creator_studio/discovery_feed.dart'
    show DiscoveryEvents, ImpressionProbe;
import '../hire/hire_page.dart' show showNotDone;
import '../hire/hire_seen.dart';
import '../market_money/seller_money_screen.dart';
import '../market_seller/analytics_screen.dart';
import '../market_seller/listing_screen.dart';
import '../market_seller/post_listing_screen.dart';
import '../market_seller/seller_deals_screens.dart';
import '../market_trust/trust_views.dart' show SellerTrustScreen;
import 'creator_actions.dart';
import 'creator_card.dart';
import 'creator_profile_screen.dart';
import 'creators_page.dart' show copyInviteLink, sellerEvent;
import 'mv_ui.dart';

/// Seller Home of Marketplace V2 on the phone: each block from real data only (D1, D13).

/// Three creators in a row; "More creators" are the next three.
const int _row = 3;

/// A block whose route an older API does not know is left out, never an error.
bool notThere(Object? error) =>
    error is ApiError && error.code == ApiErrorCode.notFound;

/// What to do about a job of the shop, and where.
void doSellerJob(
  BuildContext context,
  String key,
  ValueChanged<String> onNavigate,
) => switch (key) {
  'check' => onNavigate('orders:actionNeeded'),
  'ship' => onNavigate('orders:confirmed'),
  'messages' => onNavigate('messages'),
  'requests' => opens(context, () => const SellerRequestsScreen())(),
  'statement' => opens(context, () => const SellerMoneyScreen())(),
  _ => opens(context, () => const SellerTrustScreen())(),
};

(String label, String action) sellerJobWords(
  BuildContext context,
  OpenJob job,
) {
  final n = <String, Object?>{'n': job.count};
  return job.key == 'reviews'
      ? (context.mv('trust.toWrite', n), context.mv('trust.toWriteCta'))
      : (
          context.mv('sh.need.${job.key}', n),
          context.mv('sh.need.${job.key}Cta'),
        );
}

const Map<String, IconData> _jobIcons = <String, IconData>{
  'check': Icons.fact_check_outlined,
  'ship': Icons.local_shipping_outlined,
  'requests': Icons.how_to_reg_outlined,
  'statement': Icons.receipt_long_outlined,
  'messages': Icons.forum_outlined,
  'reviews': Icons.star_outline_rounded,
};

/// "Today in your shop": invited, applied, working together, then one row per open job.
class ShopToday extends ConsumerWidget {
  const ShopToday({required this.onNavigate, super.key});

  final ValueChanged<String> onNavigate;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final answer = ref.watch(sellerCountsProvider);
    final counts = answer.valueOrNull;
    if (counts == null) {
      return answer.hasError
          ? MvPanel(
              children: <Widget>[
                MvHead(context.mv('mv.h.shop')),
                MvError(
                  answer.error!,
                  onRetry: () => ref.invalidate(sellerCountsProvider),
                ),
              ],
            )
          : const MvWait(height: 220);
    }
    int? number(String key) => (counts[key] as num?)?.toInt();
    final money =
        ref.watch(authControllerProvider).profile?.can('money.view') ?? false;
    final due = money ? ref.watch(statementsDueProvider).valueOrNull ?? 0 : 0;
    // Only a shop with a deal or a hire can have a review to write.
    final worked = (number('contracts') ?? 0) + (number('hires') ?? 0) > 0;
    final reviews = worked
        ? ref.watch(reviewCountProvider).valueOrNull ?? 0
        : 0;
    final jobs = sellerNeeds(counts, statementsDue: due, toReview: reviews);
    // Three zeros say nothing; an older API leaves a number out.
    final boxes = <(String, int, VoidCallback)>[
      for (final (label, key, onTap) in <(String, String, VoidCallback)>[
        (
          'mv.h.invited',
          'invites',
          opens(context, () => const SellerRequestsScreen()),
        ),
        (
          'mv.h.applied',
          'requests',
          opens(context, () => const SellerRequestsScreen()),
        ),
        (
          'mv.h.agreed',
          'creators',
          opens(context, () => const SellerContractsScreen()),
        ),
      ])
        if (number(key) case final int value) (label, value, onTap),
    ];
    return MvPanel(
      key: const ValueKey<String>('home-today'),
      children: <Widget>[
        MvHead(context.mv('mv.h.shop')),
        if (boxes.any((box) => box.$2 > 0))
          MvEqualRow(
            children: <Widget>[
              for (final (label, value, onTap) in boxes)
                MvBox(
                  value: context.digits(value),
                  label: context.mv(label),
                  color: label == 'mv.h.applied' && value > 0
                      ? EcomsbdColors.brandSoft
                      : EcomsbdColors.cell,
                  onTap: onTap,
                ),
            ],
          ),
        if (jobs.isEmpty)
          Text.rich(
            TextSpan(
              children: <InlineSpan>[
                TextSpan(
                  text: '${context.mv('sh.caughtUp')}. ',
                  style: mvStrong,
                ),
                TextSpan(text: context.mv('sh.caughtUpHint')),
              ],
            ),
            style: mvSoft,
          ),
        for (final (i, job) in jobs.indexed)
          MvLine(
            key: ValueKey<String>('today-${job.key}'),
            lead: MvMark(_jobIcons[job.key]!),
            title: sellerJobWords(context, job).$1,
            action: MvButton(
              sellerJobWords(context, job).$2,
              look: i == 0 ? MvLook.main : MvLook.plain,
              onPressed: () => doSellerJob(context, job.key, onNavigate),
            ),
          ),
      ],
    );
  }
}

/// "Creators for you": the matched feed for a verified shop, else the open search. A niche
/// chip looks that niche up; the chips are the niches of the creators already here, so none
/// leads to an empty row.
class CreatorsForYou extends ConsumerStatefulWidget {
  const CreatorsForYou({
    required this.matched,
    required this.matches,
    required this.onSeeAll,
    super.key,
  });

  /// The shop may use the matched feed.
  final bool matched;
  final List<CreatorModel> matches;
  final VoidCallback onSeeAll;

  @override
  ConsumerState<CreatorsForYou> createState() => _CreatorsForYouState();
}

class _CreatorsForYouState extends ConsumerState<CreatorsForYou> {
  late final DiscoveryEvents _events = DiscoveryEvents.to(
    ref.read(analyticsRepositoryProvider).sellerEvents,
  );
  bool _used = false;
  String? _niche;

  @override
  void dispose() {
    if (_used) _events.dispose();
    super.dispose();
  }

  void _track(Map<String, dynamic> event) {
    _used = true;
    _events.track(event);
  }

  @override
  Widget build(BuildContext context) {
    final feed = widget.matched ? ref.watch(sellerHomeFeedProvider) : null;
    final page = feed?.valueOrNull;
    final matched = <SellerFeedItem>[
      for (final item in page?.items ?? const <SellerFeedItem>[])
        if (item.creator.isNotEmpty) item,
    ];
    // Not verified yet, or nothing matched so far: the creators everybody may look at.
    final open =
        feed == null ||
        (page != null && matched.isEmpty) ||
        (feed.hasError && page == null);
    final searching = _niche != null || open;
    final search = CreatorSearch(niche: _niche, limit: _row);
    final found = searching ? ref.watch(creatorSearchProvider(search)) : null;
    final all = open
        ? ref
              .watch(creatorSearchProvider(const CreatorSearch(limit: _row)))
              .valueOrNull
        : null;
    final items = found?.valueOrNull?.items;
    if (open && _niche == null && items != null && items.isEmpty) {
      return const SizedBox.shrink();
    }
    final niches = nichesOf(<CreatorModel>[
      for (final item in matched) CreatorModel.fromFeed(item.creator),
      ...widget.matches,
      for (final row in all?.items ?? const <ExploreRow>[]) row.creator,
    ]);
    return MvColumn(
      key: const ValueKey<String>('home-creators'),
      children: <Widget>[
        MvHead(
          context.mv('mv.h.forYou'),
          trailing: MvLink(
            context.mv('mv.h.all'),
            onPressed: widget.onSeeAll,
            end: true,
          ),
        ),
        if (niches.length > 1 || _niche != null)
          MvRail(
            gap: 8,
            children: <Widget>[
              MvChip(
                context.mv('mv.h.chip'),
                on: _niche == null,
                onTap: () => setState(() => _niche = null),
              ),
              for (final niche in niches)
                MvChip(
                  context.niche(niche),
                  key: ValueKey<String>('home-niche-$niche'),
                  on: niche == _niche,
                  onTap: () => setState(() => _niche = niche),
                ),
            ],
          ),
        if (found?.error != null && items == null)
          MvError(
            found!.error!,
            onRetry: () => ref.invalidate(creatorSearchProvider(search)),
          )
        else if (searching ? items == null : page == null)
          const MvWait(height: 420)
        else if (searching)
          items!.isEmpty
              ? Text(context.mv('mv.h.empty'), style: mvSoft)
              : FoundCards(items)
        else
          MvSideCards(
            children: <Widget>[
              for (final item in matched.take(_row))
                _card(context, item, page!),
            ],
          ),
      ],
    );
  }

  Widget _card(BuildContext context, SellerFeedItem item, SellerFeedPage page) {
    final reason = item.why.where((one) => one['code'] != 'MATCH').firstOrNull;
    return ImpressionProbe(
      onSeen: () {
        if (_events.seenOnce(page.requestId, item.creatorId)) {
          _track(sellerEvent('impression', item, page));
        }
      },
      child: CreatorCard(
        Subject(
          CreatorModel.fromFeed(item.creator),
          where: FeedPosition(
            surface: page.eventSurface,
            requestId: page.requestId,
            position: item.position,
          ),
          listingId: item.inviteListingId,
          saved: item.saved,
        ),
        why: reason == null ? null : reasonText(reason, context.mv),
        onOpen: () => _track(sellerEvent('open', item, page)),
      ),
    );
  }
}

/// Creators the search found, side by side.
class FoundCards extends ConsumerWidget {
  const FoundCards(this.items, {super.key});

  final List<ExploreRow> items;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final kept = <String>{
      for (final list in ref.watch(shortlistsProvider).valueOrNull ?? const [])
        ...list.handles,
    };
    return MvSideCards(
      children: <Widget>[
        for (final row in items)
          HireSeen(
            surface: 'explore',
            id: row.creator.handle,
            child: CreatorCard(
              Subject(row.creator, saved: kept.contains(row.creator.handle)),
              why: row.reason == null
                  ? null
                  : context.maybe('hire.ex.reason.${row.reason}'),
              onOpen: () => ref
                  .read(hireEventsProvider)
                  .hireOpened('explore', row.creator.handle),
            ),
          ),
      ],
    );
  }
}

/// Three creators who are not on this page yet.
class MoreCreators extends ConsumerWidget {
  const MoreCreators({
    required this.shown,
    required this.matched,
    required this.onSeeAll,
    super.key,
  });

  /// The creators of today's matches.
  final List<CreatorModel> shown;
  final bool matched;
  final VoidCallback onSeeAll;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final feed = matched ? ref.watch(sellerHomeFeedProvider) : null;
    if (feed != null && feed.isLoading && !feed.hasValue) {
      return const MvWait(height: 420);
    }
    final above = <String>{
      for (final creator in shown) creator.handle,
      for (final item in feed?.valueOrNull?.items ?? const <SellerFeedItem>[])
        if (item.handle.isNotEmpty) item.handle,
    };
    // Without a matched feed the three above are the search's first three.
    final skip = feed?.valueOrNull?.items.isNotEmpty ?? false ? 0 : _row;
    // Enough that three are left after the ones above.
    final answer = ref.watch(
      creatorSearchProvider(CreatorSearch(limit: above.length + skip + _row)),
    );
    final page = answer.valueOrNull;
    if (page == null) {
      return answer.hasError
          ? const SizedBox.shrink()
          : const MvWait(height: 420);
    }
    final items = page.items
        .skip(skip)
        .where((row) => !above.contains(row.creator.handle))
        .take(_row)
        .toList();
    if (items.isEmpty) return const SizedBox.shrink();
    return MvColumn(
      key: const ValueKey<String>('home-more'),
      children: <Widget>[
        MvHead(
          context.mv('mv.h.more'),
          trailing: MvLink(
            context.mv('mv.h.all'),
            onPressed: onSeeAll,
            end: true,
          ),
        ),
        FoundCards(items),
      ],
    );
  }
}

/// "Creators brought you": the last seven days, the bars, and the best of them.
class BroughtYou extends ConsumerWidget {
  const BroughtYou({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final answer = ref.watch(sellerOverviewProvider);
    final data = answer.valueOrNull;
    if (data == null && notThere(answer.error)) return const SizedBox.shrink();
    int number(Json from, String key) => (from[key] as num?)?.toInt() ?? 0;
    final current = jsonMap(data?['current']);
    final orders = number(current, 'orders');
    final rate = (current['delivery_rate_bps'] as num?)?.toInt();
    final best = jsonMap(data?['best']);
    final handle = best['handle'] as String?;
    final name = best['name'] as String? ?? '';
    return MvPanel(
      key: const ValueKey<String>('home-overview'),
      children: <Widget>[
        MvHead(
          context.mv('mv.h.brought'),
          trailing: MvLink(
            context.mv('sh.days7'),
            key: const ValueKey<String>('home-analytics'),
            onPressed: opens(context, () => const SellerAnalyticsScreen()),
            end: true,
          ),
        ),
        if (data == null)
          answer.hasError
              ? MvError(
                  answer.error!,
                  onRetry: () => ref.invalidate(sellerOverviewProvider),
                )
              : const MvWait(height: 150)
        else if (orders == 0)
          Text(context.mv('sh.noOrdersYet'), style: mvSoft)
        else ...<Widget>[
          Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: <Widget>[
              Expanded(
                child: Text.rich(
                  TextSpan(
                    children: <InlineSpan>[
                      TextSpan(
                        text: context.digits(orders),
                        style: EcomsbdType.screenTitle.copyWith(
                          fontSize: 40,
                          color: EcomsbdColors.ink,
                        ),
                      ),
                      TextSpan(
                        text:
                            ' ${context.mv('mv.h.orders', <String, Object?>{'n': orders})}',
                      ),
                    ],
                  ),
                  style: mvStrong,
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: _Bars(<int>[
                  for (final point in jsonRows(data['series']))
                    number(point, 'orders'),
                ], total: orders),
              ),
            ],
          ),
          MvNumbers(<(String, String)>[
            (
              context.digits(number(current, 'delivered')),
              context.mv('mv.h.delivered'),
            ),
            if (rate != null) (context.percent(rate), context.mv('mv.h.rate')),
            (
              context.taka(number(data, 'to_pay_paisa')),
              context.mv('mv.h.toPay'),
            ),
          ]),
        ],
        if (best.isNotEmpty) ...<Widget>[
          const Divider(height: 1, color: EcomsbdColors.line),
          MvLine(
            key: const ValueKey<String>('home-best'),
            lead: MvThumb(name: name.isEmpty ? handle ?? '?' : name, url: null),
            title: context.mv('mv.h.best', <String, Object?>{
              'name': name.isEmpty ? '@${handle ?? ''}' : firstNameOf(name),
              'days': number(data!, 'days'),
            }),
            sub: context.mv('mv.h.bestOrders', <String, Object?>{
              'n': number(best, 'orders'),
            }),
            action: MvButton(
              context.mv('mv.h.thanks'),
              onPressed: () => unawaited(
                handle == null
                    ? openMv<void>(context, const SellerInboxScreen())
                    : openCreatorChat(
                        context,
                        ref,
                        handle: handle,
                        name: name.isEmpty ? '@$handle' : firstNameOf(name),
                      ),
              ),
            ),
          ),
        ],
      ],
    );
  }
}

/// The days of the week as bars; the newest is in the shop's colour.
class _Bars extends StatelessWidget {
  const _Bars(this.orders, {required this.total});

  final List<int> orders;
  final int total;

  @override
  Widget build(BuildContext context) => Semantics(
    label: context.mv('sh.barsLabel', <String, Object?>{'n': total}),
    child: SizedBox(
      height: 64,
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.end,
        children: <Widget>[
          for (final (i, height) in barHeights(orders).indexed)
            Expanded(
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 2),
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    color: i == orders.length - 1
                        ? EcomsbdColors.orange
                        : const Color(0xFFFFC7AF),
                    borderRadius: const BorderRadius.vertical(
                      top: Radius.circular(5),
                    ),
                  ),
                  child: SizedBox(
                    height: 4 + 60 * height,
                    width: double.infinity,
                  ),
                ),
              ),
            ),
        ],
      ),
    ),
  );
}

/// Posts whose orders were delivered, as a band; never the shop, never the count (D2).
class SoldVideos extends StatelessWidget {
  const SoldVideos(this.items, {super.key});

  final List<SoldVideo> items;

  @override
  Widget build(BuildContext context) => MvColumn(
    key: const ValueKey<String>('sold-videos'),
    children: <Widget>[
      MvHead(context.mv('mv.s.title'), sub: context.mv('mv.s.sub')),
      MvRail(
        children: <Widget>[
          for (final item in items.take(6)) _tile(context, item),
        ],
      ),
    ],
  );

  Widget _tile(BuildContext context, SoldVideo item) {
    final grow = MediaQuery.textScalerOf(context).scale(100) / 100;
    final by = <String>[
      item.by.name,
      platformLabel(item.platform),
    ].where((part) => part.isNotEmpty).join(' · ');
    return Semantics(
      button: true,
      child: GestureDetector(
        onTap: item.by.handle == null
            ? null
            : opens(
                context,
                () => CreatorProfileScreen(handle: item.by.handle!),
              ),
        child: ClipRRect(
          borderRadius: const BorderRadius.all(Radius.circular(16)),
          child: SizedBox(
            width: 172,
            height: 272 * (1 + (grow - 1) * 0.4),
            child: Stack(
              fit: StackFit.expand,
              children: <Widget>[
                MvPhoto(
                  name: item.by.name,
                  url: item.by.imageUrl,
                  niche: item.by.category,
                ),
                const MvShade(),
                const Positioned(
                  left: 12,
                  top: 12,
                  child: CircleAvatar(
                    radius: 17,
                    backgroundColor: Color(0xF0FFFFFF),
                    child: Icon(
                      Icons.play_arrow_rounded,
                      size: 21,
                      color: EcomsbdColors.ink,
                    ),
                  ),
                ),
                Positioned(
                  left: 12,
                  right: 12,
                  bottom: 12,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(
                        context.digits(item.band),
                        style: EcomsbdType.screenTitle.copyWith(
                          color: Colors.white,
                        ),
                      ),
                      Text(
                        context.mv('mv.s.unit', <String, Object?>{
                          'n': item.days,
                        }),
                        style: mvStrong.copyWith(
                          fontSize: 13,
                          color: Colors.white,
                        ),
                      ),
                      Text(
                        by,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: mvSoft.copyWith(
                          fontSize: 12.5,
                          color: Colors.white,
                        ),
                      ),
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

/// "What can your budget get?": at most three creators, each with the fee in the price (D10).
class BudgetFinder extends ConsumerStatefulWidget {
  const BudgetFinder({super.key});

  @override
  ConsumerState<BudgetFinder> createState() => _BudgetFinderState();
}

class _BudgetFinderState extends ConsumerState<BudgetFinder> {
  /// The slider rests this long before the API is asked again.
  static const Duration _rest = Duration(milliseconds: 350);

  Timer? _timer;
  int _taka = budgetStart;
  int _asked = budgetStart;
  List<BudgetRow>? _rows;

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  void _move(double value) {
    setState(() => _taka = (value / budgetStep).round() * budgetStep);
    _timer?.cancel();
    _timer = Timer(_rest, () {
      if (mounted) setState(() => _asked = _taka);
    });
  }

  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(budgetProvider(_asked * 100));
    if (notThere(answer.error)) return const SizedBox.shrink();
    final waiting = !answer.hasValue && !answer.hasError;
    // The last answer stays while the next one is on its way.
    if (answer.hasValue) _rows = answer.value;
    final rows = _rows;
    final sum = context.taka(_taka * 100);
    final soft = mvSoft.copyWith(color: const Color(0xFFC7D3E0));
    return MvPanel(
      key: const ValueKey<String>('budget-finder'),
      color: EcomsbdColors.navyMid,
      children: <Widget>[
        MvHead(context.mv('mv.b.title'), color: Colors.white),
        Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            Wrap(
              alignment: WrapAlignment.spaceBetween,
              crossAxisAlignment: WrapCrossAlignment.center,
              spacing: 10,
              children: <Widget>[
                Text(context.mv('mv.b.label'), style: soft),
                Text(
                  sum,
                  style: EcomsbdType.screenTitle.copyWith(color: Colors.white),
                ),
              ],
            ),
            Semantics(
              label: context.mv('mv.b.label'),
              child: SliderTheme(
                data: SliderTheme.of(context).copyWith(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 10,
                    vertical: 14,
                  ),
                  activeTrackColor: EcomsbdColors.orange,
                  inactiveTrackColor: const Color(0x4DFFFFFF),
                  thumbColor: EcomsbdColors.orange,
                  overlayColor: const Color(0x33FF4F0A),
                  tickMarkShape: SliderTickMarkShape.noTickMark,
                ),
                child: Slider(
                  key: const ValueKey<String>('budget-slider'),
                  min: budgetMin.toDouble(),
                  max: budgetMax.toDouble(),
                  divisions: (budgetMax - budgetMin) ~/ budgetStep,
                  value: _taka.toDouble(),
                  semanticFormatterCallback: (value) =>
                      context.taka(value.round() * 100),
                  onChanged: _move,
                ),
              ),
            ),
          ],
        ),
        if (answer.hasError && !waiting)
          MvError(
            answer.error!,
            onRetry: () => ref.invalidate(budgetProvider(_asked * 100)),
          ),
        if (rows == null && waiting)
          for (var i = 0; i < _row; i += 1)
            const DecoratedBox(
              decoration: BoxDecoration(
                color: EcomsbdColors.navyHeroUpper,
                borderRadius: BorderRadius.all(Radius.circular(12)),
              ),
              child: SizedBox(height: 72),
            ),
        if (rows != null)
          Opacity(
            opacity: waiting || _taka != _asked ? 0.6 : 1,
            child: MvColumn(
              gap: 8,
              children: <Widget>[
                for (final row in rows.take(_row)) _creator(context, row, soft),
                if (rows.isEmpty)
                  Text(
                    context.mv('mv.b.none'),
                    style: mvBody.copyWith(color: Colors.white),
                  ),
              ],
            ),
          ),
        Text(context.mv('mv.b.note'), style: soft.copyWith(fontSize: 12.5)),
      ],
    );
  }

  Widget _creator(BuildContext context, BudgetRow row, TextStyle soft) {
    final creator = row.creator;
    final pack = row.package;
    final total = context.taka(row.totalPaisa);
    final views = row.views ?? 0;
    return Material(
      color: EcomsbdColors.navyHeroUpper,
      borderRadius: const BorderRadius.all(Radius.circular(12)),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        key: ValueKey<String>('budget-${creator.handle}'),
        onTap: opens(
          context,
          () =>
              CreatorProfileScreen(handle: creator.handle, packageId: pack.id),
        ),
        child: Padding(
          padding: const EdgeInsets.all(9),
          child: Row(
            children: <Widget>[
              MvThumb(
                name: creator.name,
                url: creator.photo,
                niche: creator.niches.firstOrNull,
                size: 48,
              ),
              const SizedBox(width: 11),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      context.mv('mv.b.by', <String, Object?>{
                        'format': pack.title ?? context.format(pack.format),
                        'name': creator.name,
                      }),
                      style: mvStrong.copyWith(
                        fontSize: 14,
                        color: Colors.white,
                      ),
                    ),
                    if (views > 0)
                      Text(
                        context.mv('mv.b.views', <String, Object?>{
                          'n': context.short(views),
                        }),
                        style: soft.copyWith(fontSize: 12.5),
                      ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              Text(
                total,
                semanticsLabel: context.mv('mv.b.total', <String, Object?>{
                  'n': total,
                }),
                style: mvPrice.copyWith(fontSize: 16, color: Colors.white),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Live listings first, three of them; what a creator earns per delivered order.
class YourListings extends ConsumerWidget {
  const YourListings({required this.onSeeAll, super.key});

  final VoidCallback onSeeAll;

  static const List<String> _order = <String>[
    'ACTIVE',
    'PENDING_REVIEW',
    'REJECTED',
    'DRAFT',
    'PAUSED',
  ];

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final answer = ref.watch(myListingsProvider);
    final all = answer.valueOrNull;
    final rows = <Json>[
      for (final status in _order)
        ...?all?.where((item) => item['status'] == status),
    ];
    return MvPanel(
      key: const ValueKey<String>('home-listings'),
      children: <Widget>[
        MvHead(
          context.mv('mv.h.listings'),
          trailing: MvLink(
            context.mv('mv.h.seeAll'),
            onPressed: onSeeAll,
            end: true,
          ),
        ),
        if (all == null)
          answer.hasError
              ? MvError(
                  answer.error!,
                  onRetry: () => ref.invalidate(myListingsProvider),
                )
              : const MvWait(height: 150)
        else if (rows.isEmpty) ...<Widget>[
          Text(context.mv('mv.h.noListings'), style: mvSoft),
          MvButton(
            context.mv('mv.x.post'),
            onPressed: opens(context, () => const PostListingScreen()),
          ),
        ],
        for (final item in rows.take(_row)) _listing(context, item),
      ],
    );
  }

  Widget _listing(BuildContext context, Json item) {
    final title = listingTitle(item, bangla: context.bangla);
    final pay = earnFromTerms(
      item['terms'] is Json ? jsonMap(item['terms']) : null,
      (item['display_price_paisa'] as num?)?.toInt() ?? 0,
    );
    return MvLine(
      key: ValueKey<String>('home-listing-${item['id']}'),
      onTap: opens(context, () => ListingScreen(listingId: '${item['id']}')),
      lead: MvThumb(
        name: title,
        url: jsonStrings(item['image_urls']).firstOrNull,
        niche: item['category'] as String?,
      ),
      title: title,
      sub: context.tr('mkt.status.${item['status']}'),
      action: pay <= 0
          ? null
          : Column(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: <Widget>[
                Text(
                  context.taka(pay),
                  style: mvPrice.copyWith(
                    fontSize: 16,
                    color: EcomsbdColors.goodInk,
                  ),
                ),
                Text(
                  context.mv('mv.h.perDelivery'),
                  textAlign: TextAlign.end,
                  style: mvSoft.copyWith(fontSize: 12),
                ),
              ],
            ),
    );
  }
}

/// D2 (network-first): the only Workstation part on Home, for a shop that uses it.
class WorkstationToday extends ConsumerWidget {
  const WorkstationToday({required this.onOpen, super.key});

  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final day = ref.watch(homeMetricsProvider).valueOrNull?.value;
    if (day == null) return const SizedBox.shrink();
    return MvPanel(
      key: const ValueKey<String>('home-ws-strip'),
      children: <Widget>[
        MvHead(context.mv('ws.todayTitle')),
        MvNumbers(<(String, String)>[
          (context.digits(day.ordersToday), context.mv('ws.ordersToday')),
          (context.digits(day.deliveredToday), context.mv('ws.deliveredToday')),
          (
            context.taka(day.codOutstanding.paisa),
            context.mv('ws.codOutstanding'),
          ),
        ]),
        MvButton(
          context.mv('ws.open'),
          key: const ValueKey<String>('home-ws-open'),
          look: MvLook.navy,
          onPressed: onOpen,
        ),
      ],
    );
  }
}

/// "Know a good creator?": a creator who joins from the shop's link is fast-tracked.
class KnowCreator extends ConsumerWidget {
  const KnowCreator({required this.shop, super.key});

  final String shop;

  Future<void> _whatsapp(BuildContext context, WidgetRef ref) async {
    try {
      final url = await ref.read(sellerNetworkRepositoryProvider).inviteLink();
      if (!context.mounted) return;
      final text = context.tr('np.inviteText', <String, Object?>{
        'shop': shop,
        'url': url,
      });
      await launchUrl(
        Uri.https('wa.me', '/', <String, String>{'text': text}),
        mode: LaunchMode.externalApplication,
      );
    } on PlatformException {
      // No browser and no WhatsApp: the link can still be copied.
    } on Object catch (error) {
      if (context.mounted) showNotDone(context, error);
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) => MvPanel(
    key: const ValueKey<String>('home-invite-card'),
    color: EcomsbdColors.brandSoft,
    children: <Widget>[
      MvHead(context.mv('mv.h.know'), sub: context.mv('mv.h.knowBody')),
      MvButton(
        context.mv('mv.h.copy'),
        key: const ValueKey<String>('invite-copy'),
        look: MvLook.dark,
        onPressed: () => unawaited(copyInviteLink(context, ref)),
      ),
      MvButton(
        context.tr('np.whatsapp'),
        key: const ValueKey<String>('invite-whatsapp'),
        onPressed: () => unawaited(_whatsapp(context, ref)),
      ),
    ],
  );
}
