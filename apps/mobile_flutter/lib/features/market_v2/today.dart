import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../core/photo.dart';
import '../../data/market/analytics.dart';
import '../../data/market/discovery.dart';
import '../../data/market/market_v2.dart';
import '../../data/market/market_v2_api.dart';
import '../../design/tokens.dart';
import '../creator_studio/discovery_feed.dart' show DiscoveryEvents;
import 'creator_actions.dart';
import 'creator_profile_screen.dart';
import 'deal_cards.dart';
import 'mv_ui.dart';
import 'shop_page_screen.dart';

// --------------------------------------------------------------------- seen ---

/// Why a card or an intro video is reported.
const List<String> reportReasons = <String>['ABUSE', 'PRIVATE_INFO', 'FAKE'];

/// The cards this phone opened: their handle turns grey. Known to this phone only, for 14
/// days (D8).
class TodaySeen extends Notifier<Map<String, int>> {
  String? _raw;

  @override
  Map<String, int> build() {
    unawaited(_load());
    return const <String, int>{};
  }

  Future<void> _load() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      _raw = prefs.getString(todaySeenKey);
      state = <String, int>{...readSeen(_raw), ...state};
    } on Object {
      // No storage: every card looks new, nothing else changes.
    }
  }

  Future<void> mark(String id) async {
    _raw = markSeen(_raw, id);
    state = readSeen(_raw);
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(todaySeenKey, _raw!);
    } on Object {
      // Seen until the app closes.
    }
  }
}

final todaySeenProvider = NotifierProvider<TodaySeen, Map<String, int>>(
  TodaySeen.new,
);

// --------------------------------------------------------------------- rail ---

typedef TodayActions =
    List<Widget> Function(
      BuildContext context,
      TodayCard card,
      VoidCallback close,
    );

/// What a side may attach to its own card: the shop a listing, the creator a package.
typedef AttachOption = ({String id, String label});

const double _tileWidth = 116;
const double _tileHeight = 172;
const double _arcHeight = 24;

/// Creators' cards of the last 24 hours, and the shop's own (the seller's screens).
class SellerToday extends ConsumerStatefulWidget {
  const SellerToday({required this.answer, required this.title, super.key});

  final TodayAnswer answer;
  final String title;

  @override
  ConsumerState<SellerToday> createState() => _SellerTodayState();
}

class _SellerTodayState extends ConsumerState<SellerToday> {
  late final DiscoveryEvents _events = DiscoveryEvents.to(
    ref.read(analyticsRepositoryProvider).sellerEvents,
  );
  bool _used = false;

  @override
  void dispose() {
    if (_used) _events.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => TodayRail(
    answer: widget.answer,
    title: widget.title,
    attachOptions: () async {
      final bangla = context.bangla;
      return <AttachOption>[
        for (final row
            in await ref.read(marketV2RepositoryProvider).liveListings())
          (id: row['id'] as String, label: listingTitle(row, bangla: bangla)),
      ];
    },
    onOpen: (card) {
      _used = true;
      _events.track(<String, dynamic>{
        'type': 'open',
        'creator_tenant_id': card.by.id,
        'surface': 'seller_today',
      });
    },
    actions: (context, card, close) {
      final subject = Subject(CreatorModel.fromFace(card.by));
      return <Widget>[
        MvButton(
          context.mv('mv.today.profile'),
          key: const ValueKey<String>('today-profile'),
          onPressed: () {
            final attached = card.attachment;
            close();
            unawaited(
              openMv<void>(
                this.context,
                CreatorProfileScreen(
                  handle: subject.handle,
                  packageId: attached != null && !attached.isListing
                      ? attached.id
                      : null,
                ),
              ),
            );
          },
        ),
        InviteButton(subject, name: 'today-invite'),
      ];
    },
  );
}

/// Shops' cards of the last 24 hours, and the creator's own (the Studio).
class StudioToday extends ConsumerStatefulWidget {
  const StudioToday({required this.answer, super.key});

  final TodayAnswer answer;

  @override
  ConsumerState<StudioToday> createState() => _StudioTodayState();
}

class _StudioTodayState extends ConsumerState<StudioToday> {
  late final DiscoveryEvents _events = DiscoveryEvents(
    ref.read(discoveryRepositoryProvider),
  );
  bool _used = false;

  @override
  void dispose() {
    if (_used) _events.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => TodayRail(
    answer: widget.answer,
    title: context.mv('mv.today'),
    attachOptions: () async {
      final formats = context.format;
      return <AttachOption>[
        for (final pack
            in await ref.read(marketV2RepositoryProvider).myPackages())
          (id: pack.id, label: pack.title ?? formats(pack.format)),
      ];
    },
    onOpen: (card) {
      final attached = card.attachment;
      if (attached == null || !attached.isListing) return;
      _used = true;
      _events.track(<String, dynamic>{
        'type': 'open',
        'listing_id': attached.id,
        'surface': 'today',
      });
    },
    actions: (context, card, close) {
      final deal = card.attachment?.isListing ?? false ? card.attachment : null;
      return <Widget>[
        MvButton(
          context.mv('mv.seeShop'),
          look: deal == null ? MvLook.main : MvLook.plain,
          onPressed: () {
            close();
            unawaited(
              openMv<void>(this.context, ShopPageScreen(shopId: card.by.id)),
            );
          },
        ),
        if (deal != null)
          MvButton.main(
            context.mv('mv.seeDeal'),
            key: const ValueKey<String>('today-deal'),
            onPressed: () {
              close();
              openDeal(
                this.context,
                DealCard(<String, dynamic>{
                  ...deal.json,
                  'seller_name': card.by.name,
                }),
              );
            },
          ),
      ];
    },
  );
}

/// Today: cards that live 24 hours, own first. Both sides use it; what a card's buttons do
/// is the page's ([actions]).
class TodayRail extends ConsumerStatefulWidget {
  const TodayRail({
    required this.answer,
    required this.title,
    required this.attachOptions,
    required this.actions,
    this.onOpen,
    super.key,
  });

  final TodayAnswer answer;
  final String title;

  /// Read when the form opens.
  final Future<List<AttachOption>> Function() attachOptions;
  final ValueChanged<TodayCard>? onOpen;
  final TodayActions actions;

  @override
  ConsumerState<TodayRail> createState() => _TodayRailState();
}

class _TodayRailState extends ConsumerState<TodayRail> {
  final Set<String> _gone = <String>{};

  void _show(TodayCard card) {
    unawaited(ref.read(todaySeenProvider.notifier).mark(card.id));
    if (!card.mine) widget.onOpen?.call(card);
  }

  Future<void> _open(List<TodayCard> cards, int at) => openTodayViewer(
    context,
    cards: cards,
    at: at,
    onShow: _show,
    actions: widget.actions,
    onReport: (card, reason) async {
      await ref.read(marketV2RepositoryProvider).reportToday(card.id, reason);
      if (mounted) setState(() => _gone.add(card.id));
    },
    onEnd: (card) async {
      await ref.read(marketV2RepositoryProvider).endToday(card.id);
      if (!mounted) return;
      setState(() => _gone.add(card.id));
      ref.invalidate(todayProvider);
    },
  );

  Future<void> _compose() async {
    final seller = MvSideScope.of(context) == MvSide.seller;
    final posted = await showMvSheet<TodayCard>(
      context,
      title: context.mv(seller ? 'mv.today.show' : 'mv.today.free'),
      builder: (_) => TodayComposer(
        kinds: widget.answer.kinds,
        live: widget.answer.cards
            .where(
              (card) => card.mine && !card.removed && card.state != 'ENDED',
            )
            .length,
        max: widget.answer.maxLive,
        attachOptions: widget.attachOptions,
      ),
    );
    if (posted == null || !mounted) return;
    mvToast(context, context.mv(posted.held ? 'mv.today.held' : 'mv.c.posted'));
    ref.invalidate(todayProvider);
  }

  @override
  Widget build(BuildContext context) {
    final seen = ref.watch(todaySeenProvider);
    final answer = widget.answer;
    final cards = railCards(<TodayCard>[
      for (final card in answer.cards)
        if (!_gone.contains(card.id)) card,
    ]);
    if (!answer.enabled || (cards.isEmpty && !answer.canPost)) {
      return const SizedBox.shrink();
    }
    final side = MvSideScope.of(context);
    final seller = side == MvSide.seller;
    return MvColumn(
      key: const ValueKey<String>('today-rail'),
      gap: 8,
      children: <Widget>[
        MvHead(
          widget.title,
          trailing: Text(context.mv('mv.today.gone'), style: mvSoft),
        ),
        MvRail(
          children: <Widget>[
            if (answer.canPost)
              _Bag(
                arc: const Color(0xFFC3CEDA),
                child: Material(
                  color: Colors.white,
                  shape: const RoundedRectangleBorder(
                    borderRadius: EcomsbdRadii.cardMedium,
                    side: BorderSide(color: Color(0xFFC3CEDA), width: 1.5),
                  ),
                  clipBehavior: Clip.antiAlias,
                  child: InkWell(
                    key: const ValueKey<String>('today-add'),
                    onTap: () => unawaited(_compose()),
                    child: Padding(
                      padding: const EdgeInsets.all(10),
                      child: Column(
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: <Widget>[
                          CircleAvatar(
                            radius: 21,
                            backgroundColor: side.main,
                            child: Icon(Icons.add_rounded, color: side.onMain),
                          ),
                          const SizedBox(height: 8),
                          Text(
                            context.mv(
                              seller ? 'mv.today.show' : 'mv.today.free',
                            ),
                            textAlign: TextAlign.center,
                            style: mvStrong.copyWith(
                              fontSize: 13.5,
                              height: 1.2,
                            ),
                          ),
                          const SizedBox(height: 4),
                          Flexible(
                            child: Text(
                              context.mv(
                                seller
                                    ? 'mv.today.showHint'
                                    : 'mv.today.freeHint',
                              ),
                              textAlign: TextAlign.center,
                              overflow: TextOverflow.fade,
                              style: mvSoft.copyWith(
                                fontSize: 11.5,
                                height: 1.3,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            for (final (i, card) in cards.indexed)
              _Bag(
                arc: seen.containsKey(card.id)
                    ? const Color(0xFFC3CEDA)
                    : side.main,
                child: _Tile(card, onTap: () => unawaited(_open(cards, i))),
              ),
          ],
        ),
      ],
    );
  }
}

/// A tile with a handle, like a shopping bag: coloured until the card was opened.
class _Bag extends StatelessWidget {
  const _Bag({required this.arc, required this.child});

  final Color arc;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final grow = MediaQuery.textScalerOf(context).scale(100) / 100;
    return SizedBox(
      width: _tileWidth * (1 + (grow - 1) * 0.5),
      child: Column(
        children: <Widget>[
          CustomPaint(size: const Size(56, _arcHeight), painter: _Arc(arc)),
          SizedBox(
            height: _tileHeight * (1 + (grow - 1) * 0.6),
            width: double.infinity,
            child: child,
          ),
        ],
      ),
    );
  }
}

class _Arc extends CustomPainter {
  const _Arc(this.color);

  final Color color;

  @override
  void paint(Canvas canvas, Size size) => canvas.drawPath(
    Path()
      ..moveTo(7, 25)
      ..lineTo(7, 21)
      ..cubicTo(7, 0, 49, 0, 49, 21)
      ..lineTo(49, 25),
    Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = 5,
  );

  @override
  bool shouldRepaint(_Arc old) => old.color != color;
}

String _ownLabel(TodayCard card) => card.held
    ? 'mv.today.yoursHeld'
    : card.removed
    ? 'mv.today.yoursRemoved'
    : 'mv.today.yours';

class _Tile extends StatelessWidget {
  const _Tile(this.card, {required this.onTap});

  final TodayCard card;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final line = cardWords(card, context.mv, bangla: context.bangla).line;
    final face = card.by.imageUrl;
    return Semantics(
      button: true,
      excludeSemantics: true,
      onTap: onTap,
      label: context.mv('mv.today.open', <String, Object?>{
        'name': card.mine ? context.mv('mv.today.yours') : card.by.name,
        'line': line,
      }),
      child: GestureDetector(
        key: ValueKey<String>('today-${card.id}'),
        onTap: onTap,
        child: ClipRRect(
          borderRadius: EcomsbdRadii.cardMedium,
          child: Stack(
            fit: StackFit.expand,
            children: <Widget>[
              MvPhoto(
                name: card.by.name,
                url: card.imageUrl,
                niche: card.by.category,
              ),
              const MvShade(strength: 0.88),
              if (face != null && face != card.imageUrl)
                Positioned(
                  left: 8,
                  top: 8,
                  child: MvFace(
                    name: card.by.name,
                    url: face,
                    size: 38,
                    ring: true,
                  ),
                ),
              Positioned(
                left: 10,
                right: 8,
                bottom: 9,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      line,
                      maxLines: 3,
                      overflow: TextOverflow.ellipsis,
                      style: mvStrong.copyWith(
                        fontSize: 13.5,
                        height: 1.25,
                        color: Colors.white,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      card.mine
                          ? context.mv(_ownLabel(card))
                          : firstNameOf(card.by.name),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: mvSoft.copyWith(fontSize: 12, color: Colors.white),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

// ------------------------------------------------------------------- viewer ---

Future<void> openTodayViewer(
  BuildContext context, {
  required List<TodayCard> cards,
  required int at,
  required ValueChanged<TodayCard> onShow,
  required TodayActions actions,
  required Future<void> Function(TodayCard card, String reason) onReport,
  Future<void> Function(TodayCard card)? onEnd,
}) => openMv<void>(
  context,
  TodayViewer(
    cards: cards,
    at: at,
    onShow: onShow,
    actions: actions,
    onReport: onReport,
    onEnd: onEnd,
  ),
);

/// One card at a time over the whole screen, moved by the reader only: a tap on the left or
/// the right side (nothing plays by itself). Past the last one it closes.
class TodayViewer extends StatefulWidget {
  const TodayViewer({
    required this.cards,
    required this.at,
    required this.onShow,
    required this.actions,
    required this.onReport,
    this.onEnd,
    super.key,
  });

  final List<TodayCard> cards;
  final int at;
  final ValueChanged<TodayCard> onShow;
  final TodayActions actions;
  final Future<void> Function(TodayCard card, String reason) onReport;
  final Future<void> Function(TodayCard card)? onEnd;

  @override
  State<TodayViewer> createState() => _TodayViewerState();
}

class _TodayViewerState extends State<TodayViewer> {
  late int _at = widget.at;
  bool _asking = false;
  bool _busy = false;
  Object? _error;

  TodayCard get _card => widget.cards[_at];

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) widget.onShow(_card);
    });
  }

  void _close() => Navigator.of(context).pop();

  void _go(int index) {
    if (index >= widget.cards.length) return _close();
    if (index < 0) return;
    setState(() {
      _at = index;
      _asking = false;
      _error = null;
    });
    widget.onShow(_card);
  }

  Future<void> _send(Future<void> Function() work, String said) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await work();
      if (!mounted) return;
      mvToast(context, context.mv(said));
      _close();
    } on Object catch (error) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = error;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final card = _card;
    final (:line, :text) = cardWords(card, context.mv, bangla: context.bangla);
    final total = widget.cards.length;
    final white = mvBody.copyWith(color: Colors.white);
    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: SystemUiOverlayStyle.light,
      child: Scaffold(
        key: const ValueKey<String>('today-viewer'),
        backgroundColor: EcomsbdColors.navyHeroBottom,
        body: Stack(
          fit: StackFit.expand,
          children: <Widget>[
            MvPhoto(
              name: card.by.name,
              url: card.imageUrl,
              niche: card.by.category,
              letter: 120,
            ),
            const MvShade(from: 0.35, strength: 0.94),
            const DecoratedBox(
              decoration: BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topCenter,
                  end: Alignment.center,
                  colors: <Color>[Color(0xB3060F1C), Color(0x00060F1C)],
                ),
              ),
            ),
            Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                for (final (step, label) in const <(int, String)>[
                  (-1, 'mv.prev'),
                  (1, 'mv.next'),
                ])
                  Expanded(
                    flex: step < 0 ? 2 : 3,
                    child: Semantics(
                      button: true,
                      label: context.mv(label),
                      child: GestureDetector(
                        key: ValueKey<String>('today-$label'),
                        behavior: HitTestBehavior.opaque,
                        onTap: () => _go(_at + step),
                      ),
                    ),
                  ),
              ],
            ),
            SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 10, 16, 16),
                child: LayoutBuilder(
                  builder: (context, box) => Column(
                    children: <Widget>[
                      IgnorePointer(
                        child: Semantics(
                          label: context.mv('mv.today.at', <String, Object?>{
                            'n': _at + 1,
                            'total': total,
                          }),
                          child: Row(
                            children: <Widget>[
                              for (var i = 0; i < total; i += 1)
                                Expanded(
                                  child: Container(
                                    height: 3,
                                    margin: const EdgeInsets.symmetric(
                                      horizontal: 2,
                                    ),
                                    decoration: BoxDecoration(
                                      color: i <= _at
                                          ? Colors.white
                                          : const Color(0x59FFFFFF),
                                      borderRadius: EcomsbdRadii.round,
                                    ),
                                  ),
                                ),
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(height: 10),
                      Row(
                        children: <Widget>[
                          MvFace(
                            name: card.by.name,
                            url: card.by.imageUrl,
                            niche: card.by.category,
                            size: 42,
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: <Widget>[
                                Text(
                                  card.mine
                                      ? context.mv('mv.today.yours')
                                      : card.by.name,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: mvStrong.copyWith(color: Colors.white),
                                ),
                                Text(
                                  agoText(card.at, context.mv),
                                  style: white.copyWith(fontSize: 13),
                                ),
                              ],
                            ),
                          ),
                          IconButton(
                            key: const ValueKey<String>('today-close'),
                            onPressed: _close,
                            tooltip: context.mv('mv.close'),
                            constraints: const BoxConstraints(
                              minWidth: EcomsbdTouch.minTarget,
                              minHeight: EcomsbdTouch.minTarget,
                            ),
                            style: IconButton.styleFrom(
                              backgroundColor: const Color(0x4D060F1C),
                            ),
                            icon: const Icon(
                              Icons.close_rounded,
                              color: Colors.white,
                            ),
                          ),
                        ],
                      ),
                      Expanded(
                        child: Align(
                          alignment: Alignment.bottomCenter,
                          child: SingleChildScrollView(
                            reverse: true,
                            child: MvColumn(
                              gap: 10,
                              children: <Widget>[
                                Text(
                                  line,
                                  style: EcomsbdType.pageTitle.copyWith(
                                    color: Colors.white,
                                  ),
                                ),
                                if (text.isNotEmpty) Text(text, style: white),
                                if (card.mine && (card.held || card.removed))
                                  Text(
                                    context.mv(
                                      card.held
                                          ? 'mv.today.held'
                                          : 'mv.today.removed',
                                    ),
                                    key: const ValueKey<String>('today-state'),
                                    style: white.copyWith(
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                if (card.attachment != null)
                                  _Attachment(card.attachment!),
                                if (_error != null) MvError(_error!),
                                ..._foot(card),
                              ],
                            ),
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  List<Widget> _foot(TodayCard card) {
    if (_asking) {
      return <Widget>[
        Text(
          context.mv('mv.report.title'),
          style: mvStrong.copyWith(color: Colors.white),
        ),
        for (final reason in reportReasons)
          MvButton(
            context.mv('mv.report.$reason'),
            key: ValueKey<String>('report-$reason'),
            onPressed: _busy
                ? null
                : () => unawaited(
                    _send(
                      () => widget.onReport(card, reason),
                      'mv.report.done',
                    ),
                  ),
          ),
        Center(
          child: MvLink(
            context.mv('mv.cancel'),
            color: Colors.white,
            onPressed: () => setState(() => _asking = false),
          ),
        ),
      ];
    }
    if (card.mine) {
      final end = widget.onEnd;
      return <Widget>[
        if (end != null)
          MvButton(
            context.mv('mv.today.end'),
            key: const ValueKey<String>('today-end'),
            onPressed: _busy
                ? null
                : () => unawaited(_send(() => end(card), 'mv.today.ended')),
          ),
      ];
    }
    return <Widget>[
      if (_problem(card) case final Widget problem) problem,
      MvButtonRow(children: widget.actions(context, card, _close)),
      if (!card.auto)
        Center(
          child: MvLink(
            context.mv('mv.report'),
            key: const ValueKey<String>('today-report'),
            color: Colors.white,
            onPressed: () => setState(() => _asking = true),
          ),
        ),
    ];
  }

  /// Why an invite from here was refused.
  Widget? _problem(TodayCard card) => card.by.seller
      ? null
      : Consumer(
          builder: (context, ref, _) {
            final problem = ref
                .watch(creatorActionsProvider)
                .problems[card.by.handle];
            return problem == null ? const SizedBox.shrink() : MvError(problem);
          },
        );
}

/// The package or listing the card is about, with its price as it is now.
class _Attachment extends StatelessWidget {
  const _Attachment(this.item);

  final TodayAttachment item;

  @override
  Widget build(BuildContext context) {
    final String title;
    final String? under;
    final int? paisa;
    if (item.isListing) {
      title = item.title(bangla: context.bangla);
      paisa = item.perDeliveredPaisa;
      under = paisa == null ? null : context.mv('mv.h.perDelivery');
    } else {
      final pack = item.package;
      final price = PackagePrice.of(pack.terms);
      title = pack.title ?? context.format(pack.format);
      paisa = price.basis == PriceBasis.total ? price.paisa : null;
      under =
          '${context.mv('mv.readyIn', <String, Object?>{'n': pack.deliveryDays})}, '
          '${pack.revisions > 0 ? context.mv('mv.changes', <String, Object?>{'n': pack.revisions}) : context.mv('mv.noChanges')}';
    }
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
      decoration: const BoxDecoration(
        color: Colors.white,
        borderRadius: EcomsbdRadii.row,
      ),
      child: Row(
        children: <Widget>[
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(title, style: mvStrong),
                if (under != null) Text(under, style: mvSoft),
              ],
            ),
          ),
          if (paisa != null && paisa > 0) ...<Widget>[
            const SizedBox(width: 10),
            Text(context.taka(paisa), style: mvPrice),
          ],
        ],
      ),
    );
  }
}

// ----------------------------------------------------------------- composer ---

/// A side's own card of Today: a photo, one line, a little text and what it is about, for
/// 24 hours. It closes with the new card.
class TodayComposer extends ConsumerStatefulWidget {
  const TodayComposer({
    required this.kinds,
    required this.live,
    required this.max,
    required this.attachOptions,
    super.key,
  });

  final List<String> kinds;
  final int live;
  final int max;
  final Future<List<AttachOption>> Function() attachOptions;

  @override
  ConsumerState<TodayComposer> createState() => _TodayComposerState();
}

class _TodayComposerState extends ConsumerState<TodayComposer> {
  final TextEditingController _line = TextEditingController();
  final TextEditingController _text = TextEditingController();
  late String _kind = widget.kinds.firstOrNull ?? '';
  List<AttachOption> _options = const <AttachOption>[];
  Uint8List? _photo;
  bool _badPhoto = false;
  bool _reading = false;
  bool _busy = false;
  String? _attached;
  Object? _error;

  @override
  void initState() {
    super.initState();
    if (widget.live < widget.max) unawaited(_loadOptions());
  }

  Future<void> _loadOptions() async {
    try {
      final options = await widget.attachOptions();
      if (mounted) setState(() => _options = options);
    } on Object {
      // Nothing to attach: the card goes without.
    }
  }

  @override
  void dispose() {
    _line.dispose();
    _text.dispose();
    super.dispose();
  }

  Future<void> _pick() async {
    final bytes = await ref.read(photoPickerProvider)();
    if (bytes == null || !mounted) return;
    setState(() => _reading = true);
    final made = await ref.read(photoMakerProvider)(bytes);
    if (!mounted) return;
    setState(() {
      _reading = false;
      _badPhoto = made == null;
      _photo = made ?? _photo;
    });
  }

  Future<void> _post() async {
    final photo = _photo;
    final line = _line.text.trim();
    if (photo == null || line.isEmpty) return;
    final seller = MvSideScope.of(context) == MvSide.seller;
    setState(() {
      _busy = true;
      _error = null;
    });
    final text = _text.text.trim();
    try {
      final card = await ref
          .read(marketV2RepositoryProvider)
          .postToday(
            photo: photo,
            kind: _kind,
            line: line,
            text: text.isEmpty ? null : text,
            listingId: seller ? _attached : null,
            packageId: seller ? null : _attached,
          );
      if (mounted) Navigator.of(context).pop(card);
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
    if (widget.live >= widget.max) {
      return MvNote(
        context.mv('mv.c.full', <String, Object?>{'n': widget.live}),
        key: const ValueKey<String>('today-full'),
      );
    }
    final side = MvSideScope.of(context);
    final seller = side == MvSide.seller;
    final photo = _photo;
    final words = photo == null ? EcomsbdColors.ink : Colors.white;
    return MvColumn(
      key: const ValueKey<String>('today-composer'),
      children: <Widget>[
        Material(
          color: EcomsbdColors.cell,
          shape: const RoundedRectangleBorder(
            borderRadius: EcomsbdRadii.row,
            side: BorderSide(color: Color(0xFFC3CEDA)),
          ),
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            key: const ValueKey<String>('today-photo'),
            onTap: _busy || _reading ? null : () => unawaited(_pick()),
            child: ConstrainedBox(
              constraints: const BoxConstraints(minHeight: 190),
              child: Stack(
                alignment: Alignment.center,
                children: <Widget>[
                  if (photo != null) ...<Widget>[
                    Positioned.fill(
                      child: Image.memory(
                        photo,
                        fit: BoxFit.cover,
                        cacheWidth: 900,
                      ),
                    ),
                    const Positioned.fill(
                      child: ColoredBox(color: Color(0x73060F1C)),
                    ),
                  ],
                  Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: <Widget>[
                        if (_reading)
                          const SizedBox.square(
                            dimension: 26,
                            child: CircularProgressIndicator(strokeWidth: 3),
                          )
                        else
                          Icon(
                            Icons.add_a_photo_outlined,
                            color: words,
                            size: 28,
                          ),
                        const SizedBox(height: 8),
                        Text(
                          context.mv(
                            photo == null ? 'mv.c.photo' : 'mv.c.photoChange',
                          ),
                          textAlign: TextAlign.center,
                          style: mvStrong.copyWith(color: words),
                        ),
                        if (photo == null)
                          Text(
                            context.mv('mv.c.photoHint'),
                            textAlign: TextAlign.center,
                            style: mvSoft,
                          ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
        if (_badPhoto) MvNote(context.mv('mv.c.photoBad'), bad: true),
        Text(context.mv('mv.c.kind'), style: mvStrong),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: <Widget>[
            for (final kind in widget.kinds)
              MvChip(
                context.maybe('mv.c.kind.$kind') ?? kind,
                key: ValueKey<String>('today-kind-$kind'),
                on: _kind == kind,
                onTap: () => setState(() => _kind = kind),
              ),
          ],
        ),
        TextField(
          key: const ValueKey<String>('today-line'),
          controller: _line,
          maxLength: todayLineMax,
          textInputAction: TextInputAction.next,
          onChanged: (_) => setState(() {}),
          decoration: InputDecoration(
            labelText: context.mv('mv.c.line'),
            hintText: context.mv(seller ? 'mv.c.line.eg' : 'mv.c.line.freeEg'),
          ),
        ),
        TextField(
          key: const ValueKey<String>('today-text'),
          controller: _text,
          maxLength: todayTextMax,
          minLines: 2,
          maxLines: 4,
          decoration: InputDecoration(labelText: context.mv('mv.c.text')),
        ),
        if (_options.isNotEmpty)
          DropdownButtonFormField<String?>(
            key: const ValueKey<String>('today-attach'),
            initialValue: _attached,
            isExpanded: true,
            decoration: InputDecoration(
              labelText: context.mv(seller ? 'mv.c.listing' : 'mv.c.package'),
            ),
            items: <DropdownMenuItem<String?>>[
              DropdownMenuItem<String?>(
                child: Text(
                  context.mv(seller ? 'mv.c.listingNone' : 'mv.c.packageNone'),
                ),
              ),
              for (final option in _options)
                DropdownMenuItem<String?>(
                  value: option.id,
                  child: Text(option.label, overflow: TextOverflow.ellipsis),
                ),
            ],
            onChanged: (value) => setState(() => _attached = value),
          ),
        Text(context.mv('mv.c.rules'), style: mvSoft),
        if (_error != null) MvError(_error!),
        MvButton.main(
          context.mv(_busy ? 'mv.c.posting' : 'mv.c.post'),
          key: const ValueKey<String>('today-post'),
          onPressed: _busy || photo == null || _line.text.trim().isEmpty
              ? null
              : () => unawaited(_post()),
        ),
      ],
    );
  }
}
