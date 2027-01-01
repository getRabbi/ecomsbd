import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/hire/growth.dart' show hireGrowthRepositoryProvider;
import '../../data/market/market_v2.dart';
import '../../data/market/market_v2_api.dart';
import '../../data/seller/creators.dart';
import '../hire/ad_placement.dart' show AdPlacementGuide;
import '../hire/campaign_screens.dart' show NewHireCampaignScreen;
import '../hire/growth_widgets.dart' show LeaderboardScreen;
import '../market_v2/creator_parts.dart' show CreatorRow, wholePrices;
import '../market_v2/match_deck.dart';
import '../market_v2/mv_ui.dart';
import '../market_v2/sold_and_budget.dart' show BudgetFinder, SoldVideos;
import '../market_v2/today.dart' show SellerToday;
import 'seller_go.dart';
import 'seller_ui.dart';

/// Under the list: the other ways to a creator, each a page of its own. What costs money to
/// order (a budget, a brief, where an ad appears) belongs to the paid goals (D8, D9).
class MoreWays extends StatelessWidget {
  const MoreWays({required this.deals, required this.goal, super.key});

  /// Creator sales are open for this shop.
  final bool deals;
  final String goal;

  @override
  Widget build(BuildContext context) {
    final paid = goal != sellGoal;
    Widget way(
      String key,
      String title,
      String? hint,
      Widget Function() page,
    ) => SlLine(
      key: ValueKey<String>('way-$key'),
      title: title,
      sub: hint,
      action: const Icon(Icons.chevron_right_rounded, color: slSoft),
      onTap: opensSeller(context, page),
    );
    Widget door(String key, String title, String hint, Widget child) => way(
      key,
      context.mv(title),
      context.mv(hint),
      () => SellerPage(title: context.mv(title), children: <Widget>[child]),
    );
    return SlCard(
      key: const ValueKey<String>('more-ways'),
      title: context.mv('s.find.ways'),
      children: <Widget>[
        SlRows(
          children: <Widget>[
            if (paid) ...<Widget>[
              door(
                'budget',
                'mv.b.title',
                's.find.way.budget',
                const BudgetFinder(),
              ),
              way(
                'brief',
                context.mv('s.find.way.brief'),
                context.mv('s.work.briefsHint'),
                () => const NewHireCampaignScreen(),
              ),
              way(
                'ads',
                context.mv('ad.title'),
                context.mv('s.find.way.ads'),
                () => SellerPage(
                  title: context.mv('ad.title'),
                  children: const <Widget>[AdPlacementGuide(open: true)],
                ),
              ),
            ],
            if (deals) ...<Widget>[
              door(
                'matches',
                's.find.way.matches',
                's.find.way.matchesHint',
                _FromToday(_Part.matches, priced: paid),
              ),
              door(
                'sold',
                'mv.s.title',
                'mv.s.sub',
                _FromToday(_Part.sold, priced: paid),
              ),
              SlLine(
                key: const ValueKey<String>('way-post'),
                title: context.mv('s.work.post'),
                sub: context.mv('mv.x.noneBody'),
                action: const Icon(Icons.chevron_right_rounded, color: slSoft),
                onTap: () => openPost(context),
              ),
            ],
            door(
              'today',
              's.find.way.today',
              's.find.way.todayHint',
              _FromToday(_Part.today, priced: paid),
            ),
            door(
              'rising',
              'hire.g.spotlight',
              'hire.g.spotlightHint',
              _Rising(priced: paid),
            ),
            way(
              'boards',
              context.mv('hire.g.boards'),
              context.mv('hire.g.boardsHint'),
              () => const LeaderboardScreen(),
            ),
          ],
        ),
      ],
    );
  }
}

enum _Part { matches, sold, today }

/// A part of today's answer, read when its page is opened.
class _FromToday extends ConsumerWidget {
  const _FromToday(this.part, {required this.priced});

  final _Part part;
  final bool priced;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final answer = ref.watch(todayProvider);
    final today = answer.valueOrNull;
    if (today == null) {
      return answer.hasError
          ? MvError(answer.error!, onRetry: () => ref.invalidate(todayProvider))
          : const MvWait(height: 300);
    }
    return switch (part) {
      _Part.matches when today.matches?.creators.isNotEmpty ?? false =>
        MatchDeck(today.matches!, priced: priced),
      _Part.sold when today.sold.isNotEmpty => SoldVideos(today.sold),
      _Part.today => SellerToday(
        answer: today,
        title: context.mv('mv.today.explore'),
      ),
      _ => const NothingHere(),
    };
  }
}

class NothingHere extends StatelessWidget {
  const NothingHere({super.key});

  @override
  Widget build(BuildContext context) =>
      Text(context.mv('s.find.way.none'), style: slHint);
}

final _risingProvider = FutureProvider.autoDispose<List<CreatorModel>>(
  (ref) async => <CreatorModel>[
    for (final row in jsonRows(
      (await ref.watch(hireGrowthRepositoryProvider).spotlight())['items'],
    ))
      CreatorModel.fromExplore(row),
  ],
);

/// This week's rising creators: a new order every Dhaka week.
class _Rising extends ConsumerWidget {
  const _Rising({required this.priced});

  final bool priced;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final answer = ref.watch(_risingProvider);
    final items = answer.valueOrNull;
    if (items == null) {
      return answer.hasError
          ? MvError(
              answer.error!,
              onRetry: () => ref.invalidate(_risingProvider),
            )
          : const MvWait(height: 240);
    }
    if (items.isEmpty) return const NothingHere();
    final total = wholePrices(ref, priced ? items : const <CreatorModel>[]);
    return MvColumn(
      gap: 10,
      children: <Widget>[
        for (final creator in items)
          CreatorRow(
            creator,
            total: total(creator),
            onTap: () => openCreator(context, creator.handle),
          ),
      ],
    );
  }
}
