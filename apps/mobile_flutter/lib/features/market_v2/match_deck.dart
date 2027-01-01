import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/market/analytics.dart';
import '../../data/market/discovery.dart';
import '../../data/market/market_v2.dart';
import 'creator_actions.dart';
import 'creator_parts.dart' show wholePrices;
import '../seller/seller_go.dart' show openCreator;
import 'deal_cards.dart';
import 'mv_ui.dart';

/// The reasons of a match in words, without the percentage (it has its own pill).
List<String> matchReasons(BuildContext context, List<Json> why) => <String>[
  for (final reason in why)
    if (reason['code'] != 'MATCH')
      if (reasonText(reason, context.mv) case final String text
          when text.isNotEmpty)
        text,
];

/// Today's matches, one at a time: Skip, Save or Invite. The dots are the real number of
/// them. At the end it says when new ones come; nothing counts down (D9).
class MatchDeck extends ConsumerStatefulWidget {
  const MatchDeck(this.matches, {this.priced = true, super.key});

  final DayMatches matches;

  /// Paid jobs are open: their prices may be named (D9).
  final bool priced;

  @override
  ConsumerState<MatchDeck> createState() => _MatchDeckState();
}

class _MatchDeckState extends ConsumerState<MatchDeck> {
  late final List<CreatorMatch> _items = widget.matches.creators;

  // Opens at the first one the shop has not decided on; a reload does not start over.
  late int _at = () {
    final open = _items.indexWhere((i) => !i.passed && !i.saved && !i.invited);
    return open < 0 ? _items.length : open;
  }();
  bool _busy = false;

  void _next() {
    if (!mounted) return;
    if (_at + 1 == _items.length) showTop(context);
    setState(() => _at += 1);
  }

  Future<void> _decide(Future<bool> work) async {
    setState(() => _busy = true);
    final sent = await work;
    if (!mounted) return;
    setState(() => _busy = false);
    if (sent) _next();
  }

  @override
  Widget build(BuildContext context) {
    final total = _items.length;
    if (total == 0) return const SizedBox.shrink();
    return MvDeck(
      name: 'match',
      title: context.mv('mv.m.title', <String, Object?>{'n': total}),
      where: context.mv('mv.m.at', <String, Object?>{
        'n': _at + 1 > total ? total : _at + 1,
        'total': total,
      }),
      count: total,
      at: _at,
      next: nextLine(context, widget.matches.nextAt, 'mv.m'),
      onAgain: () => setState(() => _at = 0),
      child: _at < total ? _one(context, _items[_at]) : null,
    );
  }

  Widget _one(BuildContext context, CreatorMatch item) {
    final creator = item.creator;
    final subject = Subject(
      creator,
      where: FeedPosition(
        surface: widget.matches.surface,
        requestId: item.requestId,
        position: _at + 1,
      ),
      listingId: item.listingId,
      saved: item.saved,
      invited: item.invited,
    );
    final state = ref.watch(creatorActionsProvider);
    final saved = state.isSaved(subject);
    final problem = state.problems[creator.handle];
    final total = wholePrices(ref, <CreatorModel>[if (widget.priced) creator])(
      creator,
    );
    final price = total == null ? null : shownPrice(creator);
    final pct = matchPercent(item.why);
    final place = context.whereabouts(creator);
    final reasons = matchReasons(context, item.why).take(3).toList();
    return MvColumn(
      key: ValueKey<String>('match-${creator.handle}'),
      children: <Widget>[
        DeckPhoto(
          name: creator.name,
          url: creator.photo,
          niche: creator.niches.firstOrNull,
          pill: pct == null
              ? null
              : context.mv('mv.m.pct', <String, Object?>{'n': pct}),
          onTap: () => openCreator(context, creator.handle),
        ),
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            MvName(creator.name, verified: creator.verified, style: mvTitle),
            if (place.isNotEmpty) Text(place, style: mvSoft),
            if (item.listingTitle.isNotEmpty) ...<Widget>[
              const SizedBox(height: 6),
              Text.rich(
                TextSpan(
                  children: <InlineSpan>[
                    TextSpan(text: '${context.mv('mv.m.for')} '),
                    TextSpan(
                      text: item.listingTitle,
                      style: const TextStyle(fontWeight: FontWeight.w800),
                    ),
                  ],
                ),
                style: mvBody,
              ),
            ],
          ],
        ),
        if (reasons.isNotEmpty) MvReasons(reasons),
        if (price != null)
          Text.rich(
            TextSpan(
              children: <InlineSpan>[
                TextSpan(
                  text: price.format == null
                      ? '${context.mv('mv.from')} '
                      : '${context.mv('mv.m.price', <String, Object?>{'format': context.format(price.format!)})} ',
                ),
                TextSpan(text: context.taka(total!), style: mvPrice),
              ],
            ),
            style: mvBody,
          ),
        if (problem != null) MvError(problem),
        MvButtonRow(
          mainFlex: 2,
          children: <Widget>[
            MvButton(
              context.mv('mv.skip'),
              key: const ValueKey<String>('match-skip'),
              onPressed: _busy
                  ? null
                  : () => unawaited(
                      _decide(
                        ref
                            .read(creatorActionsProvider.notifier)
                            .act(subject, 'hide'),
                      ),
                    ),
            ),
            MvButton(
              context.mv(saved ? 'mv.saved' : 'mv.save'),
              key: const ValueKey<String>('match-save'),
              pressed: saved,
              onPressed: _busy
                  ? null
                  : saved
                  ? _next
                  : () =>
                        unawaited(_decide(saveCreator(context, ref, subject))),
            ),
            InviteButton(subject, name: 'match-invite', onSent: _next),
          ],
        ),
      ],
    );
  }
}
