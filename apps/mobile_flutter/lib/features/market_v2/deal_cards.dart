import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/market/discovery.dart';
import '../../data/market/listings.dart';
import '../../data/market/market_v2.dart';
import '../../data/network/features.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../creator_studio/discovery_feed.dart';
import '../creator_studio/studio_deals.dart';
import '../network/network_widgets.dart' show askForAccess;
import 'creator_card.dart';
import 'mv_ui.dart';
import 'shop_page_screen.dart';

/// What a deal pays per delivered parcel, by its own terms.
int dealPay(DealCard deal) {
  final terms = jsonMap(deal.json['commission']);
  return terms['basis'] == null
      ? deal.perDeliveredPaisa
      : earnFromTerms(terms, deal.feedDeal.pricePaisa);
}

/// Opens the deal's page; [confirm]: at the step that takes it, so the terms are read
/// before anything is agreed.
void openDeal(
  BuildContext context,
  DealCard deal, {
  FeedPosition? where,
  bool confirm = false,
}) => unawaited(
  openMv<void>(
    context,
    DealDetailScreen(deal: deal.feedDeal, where: where, confirm: confirm),
  ),
);

/// "Take this deal" in the creator's real state: verify first, in review, taken.
class TakeButton extends ConsumerWidget {
  const TakeButton(
    this.deal, {
    this.where,
    this.taken = false,
    this.main = true,
    this.preview = false,
    this.onOpen,
    super.key,
  });

  final DealCard deal;
  final FeedPosition? where;
  final bool taken;
  final bool main;

  /// The shop's own look at its page: nothing can be pressed.
  final bool preview;
  final VoidCallback? onOpen;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final look = main ? MvLook.main : MvLook.plain;
    final words = context.mv(deal.openToTake ? 'mv.take' : 'deal.apply');
    if (preview) return MvButton(words, look: look, onPressed: null);
    if (taken) {
      return MvButton(
        context.mv('mv.taken'),
        look: MvLook.done,
        onPressed: () => openDeal(context, deal),
      );
    }
    final gate = creatorGate(ref.watch(authControllerProvider).profile);
    if (gate == Gate.pending) {
      return MvButton(context.tr('net.pending'), look: look, onPressed: null);
    }
    if (gate != Gate.open) {
      return MvButton(
        context.mv('mv.verifyToTake'),
        look: look,
        onPressed: () => unawaited(askForAccess(context, ref)),
      );
    }
    return MvButton(
      words,
      key: ValueKey<String>('take-${deal.id}'),
      look: look,
      onPressed: () {
        onOpen?.call();
        openDeal(context, deal, where: where, confirm: true);
      },
    );
  }
}

/// ★ rating (n) and "Pays on time"; only what is known.
class ShopStrip extends StatelessWidget implements MvMaybe {
  const ShopStrip({required this.shop, required this.paysOnTime, super.key});

  final DealShop? shop;
  final bool paysOnTime;

  bool get _rated => shop?.rating != null && (shop?.reviews ?? 0) > 0;

  @override
  bool get shown => _rated || paysOnTime;

  @override
  Widget build(BuildContext context) => MvStrip(
    children: <Widget>[
      if (_rated)
        MvRating(
          rating: shop!.rating!,
          count: context.mv('mv.p.fact.reviews', <String, Object?>{
            'n': shop!.reviews,
          }),
        ),
      if (paysOnTime)
        Text(
          context.mv('mv.paysOnTime'),
          style: mvStrong.copyWith(
            fontSize: 13.5,
            color: EcomsbdColors.goodInk,
          ),
        ),
    ],
  );
}

/// Why a deal is shown. The chip of a new deal is one word, made to sit on a photo.
String dealReason(BuildContext context, ReasonChip chip) => chip.code == 'NEW'
    ? context.mv('mv.d.new')
    : chip.text(bangla: context.bangla);

class _DealPhotoCard extends StatelessWidget {
  const _DealPhotoCard({
    required this.deal,
    required this.shop,
    required this.reason,
    required this.where,
    required this.onOpen,
  });

  final DealCard deal;
  final DealShop? shop;
  final ReasonChip? reason;
  final FeedPosition where;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final title = deal.title(bangla: context.bangla);
    final pay = dealPay(deal);
    void open() {
      onOpen();
      openDeal(context, deal, where: where);
    }

    return MvPhotoCard(
      key: ValueKey<String>('deal-${deal.id}'),
      photoHeight: 178,
      onPhoto: open,
      label: title,
      photo: <Widget>[
        MvPhoto(name: title, url: deal.imageUrl, niche: deal.category),
        Positioned(
          left: 12,
          top: 12,
          right: 12,
          child: Align(
            alignment: AlignmentDirectional.centerStart,
            child: MvPill(deal.shopName),
          ),
        ),
        if (pay > 0)
          Positioned(
            right: 12,
            bottom: 12,
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
              decoration: const BoxDecoration(
                color: Color(0xF5FFFFFF),
                borderRadius: BorderRadius.all(Radius.circular(11)),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: <Widget>[
                  Text(
                    context.taka(pay),
                    style: mvPrice.copyWith(color: EcomsbdColors.goodInk),
                  ),
                  Text(
                    context.mv('mv.h.perDelivery'),
                    style: mvSoft.copyWith(fontSize: 12, height: 1.2),
                  ),
                ],
              ),
            ),
          ),
      ],
      body: <Widget>[
        Text(
          title,
          maxLines: 3,
          overflow: TextOverflow.ellipsis,
          style: mvStrong,
        ),
        ShopStrip(shop: shop, paysOnTime: deal.paysOnTime),
        if (reason != null) MvWhy(dealReason(context, reason!)),
        MvButtonRow(
          children: <Widget>[
            if (shop case final shop?)
              MvButton(
                context.mv('mv.seeShop'),
                onPressed: opens(
                  context,
                  () => ShopPageScreen(shopId: shop.id),
                ),
              )
            else
              MvButton(context.mv('mv.seeDeal'), onPressed: open),
            TakeButton(deal, where: where, onOpen: onOpen),
          ],
        ),
      ],
    );
  }
}

/// "Deals that fit you": the first three deals of the creator's own feed.
class DealsForYou extends ConsumerStatefulWidget {
  const DealsForYou({required this.feed, required this.onSeeAll, super.key});

  /// `GET /discovery/feed?surface=home`.
  final Json feed;
  final VoidCallback onSeeAll;

  @override
  ConsumerState<DealsForYou> createState() => _DealsForYouState();
}

class _DealsForYouState extends ConsumerState<DealsForYou> {
  static const int _row = 3;
  static const Set<String> _deals = <String>{'listing', 'new_from_followed'};

  late final DiscoveryEvents _events;

  @override
  void initState() {
    super.initState();
    // Not on first use: that could be while the block closes.
    _events = DiscoveryEvents(ref.read(discoveryRepositoryProvider));
  }

  @override
  void dispose() {
    _events.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final rows = jsonRows(widget.feed['items'])
        .where((row) => _deals.contains(row['item_kind'] ?? 'listing'))
        .take(_row)
        .toList();
    if (rows.isEmpty) return const SizedBox.shrink();
    final request = widget.feed['request_id'] as String? ?? '';
    return MvColumn(
      key: const ValueKey<String>('studio-deals-for-you'),
      children: <Widget>[
        MvHead(
          context.mv('mv.d.fit'),
          trailing: MvLink(
            context.mv('mv.d.all'),
            key: const ValueKey<String>('studio-see-all'),
            onPressed: widget.onSeeAll,
            end: true,
          ),
        ),
        MvSideCards(
          children: <Widget>[
            for (final row in rows)
              Builder(
                builder: (context) {
                  final deal = DealCard(row);
                  final where = FeedPosition(
                    surface: 'home',
                    requestId: request,
                    position: (row['position'] as num?)?.toInt() ?? 0,
                  );
                  final chips = jsonRows(row['reason_chips']);
                  return ImpressionProbe(
                    onSeen: () => _events.impression(deal.id, where),
                    child: _DealPhotoCard(
                      deal: deal,
                      shop: DealShop.of(row['shop']),
                      reason: chips.isEmpty
                          ? null
                          : ReasonChip.fromJson(chips.first),
                      where: where,
                      onOpen: () => _events.track(<String, dynamic>{
                        'type': 'open',
                        'listing_id': deal.id,
                        ...where.toJson(),
                      }),
                    ),
                  );
                },
              ),
          ],
        ),
      ],
    );
  }
}

/// The creator's deals of the day, one at a time: Skip, Save or take it (D9).
class DealDeck extends ConsumerStatefulWidget {
  const DealDeck(this.matches, {super.key});

  final DayMatches matches;

  @override
  ConsumerState<DealDeck> createState() => _DealDeckState();
}

class _DealDeckState extends ConsumerState<DealDeck> {
  late final List<DealMatch> _items = widget.matches.deals;

  // Opens at the first one not decided on; a reload does not start over.
  late int _at = () {
    final open = _items.indexWhere((i) => !i.passed && !i.saved && !i.taken);
    return open < 0 ? _items.length : open;
  }();

  /// Saved here: the day's list still says it was not.
  final Set<String> _saved = <String>{};
  bool _busy = false;
  Object? _error;

  void _next() {
    if (_at + 1 == _items.length) showTop(context);
    setState(() {
      _at += 1;
      _busy = false;
      _error = null;
    });
  }

  Future<void> _send(
    DealMatch item,
    FeedPosition where, {
    required bool save,
  }) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    final repository = ref.read(discoveryRepositoryProvider);
    try {
      if (save) {
        await repository.save(item.deal.id, where: where);
        _saved.add(item.deal.id);
      } else {
        // Skip asks for no reason (M-D32).
        await repository.hide(item.deal.id, null, where: where);
      }
      if (mounted) _next();
    } on Object catch (error) {
      if (mounted) {
        setState(() {
          _error = error;
          _busy = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final total = _items.length;
    if (total == 0) return const SizedBox.shrink();
    return MvDeck(
      name: 'deal',
      title: context.mv('mv.d.title', <String, Object?>{'n': total}),
      where: context.mv('mv.d.at', <String, Object?>{
        'n': _at + 1 > total ? total : _at + 1,
        'total': total,
      }),
      count: total,
      at: _at,
      next: nextLine(context, widget.matches.nextAt, 'mv.d'),
      onAgain: () => setState(() => _at = 0),
      child: _at < total ? _one(context, _items[_at]) : null,
    );
  }

  Widget _one(BuildContext context, DealMatch item) {
    final deal = item.deal;
    final shop = item.shop;
    final title = deal.title(bangla: context.bangla);
    final where = FeedPosition(
      surface: widget.matches.surface,
      requestId: item.requestId,
      position: _at + 1,
    );
    final place = <String>[
      ?context.shopKind(shop?.category),
      ?shop?.city,
    ].join(' · ');
    final saved = item.saved || _saved.contains(deal.id);
    return MvColumn(
      key: ValueKey<String>('deal-match-${deal.id}'),
      children: <Widget>[
        DeckPhoto(
          name: title,
          url: deal.imageUrl,
          niche: deal.category,
          onTap: () => openDeal(context, deal, where: where),
        ),
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            if (shop == null)
              Text(deal.shopName, style: mvTitle)
            else
              InkWell(
                onTap: opens(context, () => ShopPageScreen(shopId: shop.id)),
                child: Text(deal.shopName, style: mvTitle),
              ),
            if (place.isNotEmpty) Text(place, style: mvSoft),
            const SizedBox(height: 6),
            Text(title, style: mvStrong),
          ],
        ),
        if (item.reasons.isNotEmpty)
          MvReasons(<String>[
            for (final chip in item.reasons.take(3)) dealReason(context, chip),
          ]),
        PayLine(dealPay(deal)),
        if (_error != null) MvError(_error!),
        MvButtonRow(
          mainFlex: 2,
          children: <Widget>[
            MvButton(
              context.mv('mv.skip'),
              key: const ValueKey<String>('deal-skip'),
              onPressed: _busy
                  ? null
                  : () => unawaited(_send(item, where, save: false)),
            ),
            MvButton(
              context.mv(saved ? 'mv.saved' : 'mv.save'),
              key: const ValueKey<String>('deal-save'),
              pressed: saved,
              onPressed: _busy
                  ? null
                  : saved
                  ? _next
                  : () => unawaited(_send(item, where, save: true)),
            ),
            TakeButton(deal, where: where, taken: item.taken),
          ],
        ),
      ],
    );
  }
}

/// "You get ৳120 per delivery": never a sum, never a promise.
class PayLine extends StatelessWidget {
  const PayLine(this.paisa, {super.key});

  final int paisa;

  @override
  Widget build(BuildContext context) => paisa <= 0
      ? const SizedBox.shrink()
      : Text.rich(
          TextSpan(
            children: <InlineSpan>[
              TextSpan(text: '${context.mv('mv.youGet')} '),
              TextSpan(
                text: context.taka(paisa),
                style: mvPrice.copyWith(color: EcomsbdColors.goodInk),
              ),
              TextSpan(text: ' ${context.mv('mv.h.perDelivery')}'),
            ],
          ),
          style: mvBody,
        );
}

/// The photo of the pick of the day.
class DeckPhoto extends StatelessWidget {
  const DeckPhoto({
    required this.name,
    required this.url,
    required this.onTap,
    this.niche,
    this.pill,
    super.key,
  });

  final String name;
  final String? url;
  final String? niche;
  final VoidCallback onTap;
  final String? pill;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    label: name,
    child: GestureDetector(
      onTap: onTap,
      child: ClipRRect(
        borderRadius: const BorderRadius.all(Radius.circular(14)),
        child: SizedBox(
          height: 250,
          child: Stack(
            fit: StackFit.expand,
            children: <Widget>[
              MvPhoto(name: name, url: url, niche: niche, letter: 84),
              if (pill != null)
                Positioned(left: 12, top: 12, child: MvPill(pill!, good: true)),
            ],
          ),
        ),
      ),
    ),
  );
}

/// "New deals come tomorrow at 9 AM."
String nextLine(BuildContext context, DateTime? at, String prefix) => at == null
    ? ''
    : context.mv(
        '$prefix.${nextIsToday(at) ? 'later' : 'tomorrow'}',
        <String, Object?>{'time': nextTime(at, bangla: context.bangla)},
      );
