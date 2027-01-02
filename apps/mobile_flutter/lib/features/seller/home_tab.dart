import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../app/providers.dart';
import '../../data/last_answers.dart';
import '../../data/market/market_v2.dart';
import '../../data/market/market_v2_api.dart' show sellerCountsProvider;
import '../../data/market/setup_line.dart' show hideUntil;
import '../../data/network/features.dart';
import '../../data/network/network_access.dart';
import '../../data/seller/home.dart';
import '../billing/fee_widgets.dart' show OfferBanner;
import '../market_v2/mv_ui.dart';
import '../network/network_widgets.dart' show RequestAccessCard;
import 'seller_go.dart';
import 'seller_ui.dart';

/// The shop's Home on the phone (`PhoneHome`, `PhoneNewShop`): the one thing its page still
/// needs, what waits today, what creators sold, a few creators. One read.
class SellerHomeTab extends ConsumerWidget {
  const SellerHomeTab({required this.onNavigate, super.key});

  final ValueChanged<String> onNavigate;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final profile = ref.watch(authControllerProvider).profile;
    final asks =
        shopAccess(profile).browse ||
        (profile?.can('settings.manage') ?? false);
    final answer = asks
        ? ref.orLast(
            ref.watch(sellerFirstProvider),
            '/market/seller-home',
            SellerHomeAnswer.fromJson,
          )
        : null;
    final home = answer?.valueOrNull;
    return SellerTabBody(
      key: const ValueKey<String>('seller-home'),
      onRefresh: () async {
        ref
          ..invalidate(sellerFirstProvider)
          ..invalidate(sellerCountsProvider)
          ..invalidate(networkAccessProvider);
        await ref.read(sellerFirstProvider.future);
      },
      children: <Widget>[
        if (home != null && home.newShop)
          _NewShop(home: home, onNavigate: onNavigate)
        else if (home != null) ...<Widget>[
          _ShopLine(home.setup),
          _Needs(home: home, onNavigate: onNavigate),
          _Sales(home.totals),
          if (home.creators.isNotEmpty)
            _Creators(home.creators, onAll: () => onNavigate('creators')),
          SlButton(
            context.mv('s.home.postWide'),
            key: const ValueKey<String>('home-post'),
            big: true,
            onPressed: () => openPost(context),
          ),
          const OfferBanner(),
        ] else if (answer?.hasError ?? false)
          MvError(
            answer!.error!,
            onRetry: () => ref.invalidate(sellerFirstProvider),
          )
        else if (asks) ...const <Widget>[
          MvWait(height: 64),
          MvWait(height: 330),
          MvWait(height: 118),
        ] else
          const RequestAccessCard(),
      ],
    );
  }
}

/// "Your shop page is 80% done" and the next thing for it. Its × hides it for a week on this
/// phone; a change our team asked for brings it back.
class _ShopLine extends ConsumerStatefulWidget {
  const _ShopLine(this.setup);

  final ShopSetup setup;

  @override
  ConsumerState<_ShopLine> createState() => _ShopLineState();
}

class _ShopLineState extends ConsumerState<_ShopLine> {
  int? _until;
  bool _read = false;

  String get _key =>
      'ecomsbd.shopsetup.${ref.read(authControllerProvider).profile?.activeTenant?.id ?? ''}';

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    int? until;
    try {
      until = int.tryParse(
        (await SharedPreferences.getInstance()).getString(_key) ?? '',
      );
    } on Object {
      // Without a memory the line is shown.
    }
    if (mounted) {
      setState(() {
        _until = until;
        _read = true;
      });
    }
  }

  Future<void> _hide() async {
    final until = hideUntil(DateTime.now());
    setState(() => _until = int.parse(until));
    try {
      await (await SharedPreferences.getInstance()).setString(_key, until);
    } on Object {
      // It comes back next time.
    }
  }

  @override
  Widget build(BuildContext context) {
    final setup = widget.setup;
    final next = setup.next;
    final change = setup.needsChange;
    final hidden =
        !change && (_until ?? 0) > DateTime.now().millisecondsSinceEpoch;
    if (!_read || hidden || (next == null && !change)) {
      return const SizedBox.shrink();
    }
    final large = slLarge(context);
    final button = SlButton.main(
      context.mv(change ? 's.set.changeGo' : 's.set.go.${next!.key}'),
      key: const ValueKey<String>('shop-line-go'),
      onPressed: () =>
          openShop(context, part: change ? null : partOf(next!.key)),
    );
    final close = change
        ? null
        : IconButton(
            onPressed: () => unawaited(_hide()),
            tooltip: context.mv('s.set.hide'),
            icon: const Icon(Icons.close_rounded, size: 20, color: slSoft),
          );
    final words = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          context.mv(change ? 's.set.change' : 's.set.done', <String, Object?>{
            'n': setup.score,
          }),
          style: slStrong,
        ),
        Text(
          change
              ? setup.reason ?? ''
              : context.mv('s.set.gain', <String, Object?>{
                  'what': context.mv('s.set.short.${next!.key}'),
                  'n': next.gain,
                }),
          style: slHint,
        ),
      ],
    );
    return SlCard(
      key: const ValueKey<String>('shop-line'),
      children: <Widget>[
        Row(
          children: <Widget>[
            SlRing(setup.score),
            const SizedBox(width: 11),
            Expanded(child: words),
            const SizedBox(width: 8),
            if (!large)
              ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 118),
                child: button,
              ),
            ?close,
          ],
        ),
        if (large) button,
      ],
    );
  }
}

const Map<String, IconData> _icons = <String, IconData>{
  'DRAFT': Icons.play_circle_outline_rounded,
  'POST': Icons.play_circle_outline_rounded,
  'PROBLEM': Icons.report_gmailerrorred_rounded,
  'PAY': Icons.account_balance_wallet_outlined,
  'PAY_JOB': Icons.account_balance_wallet_outlined,
  'PAY_JOBS': Icons.account_balance_wallet_outlined,
  'BILL': Icons.request_quote_outlined,
  'CHECK': Icons.inbox_outlined,
  'CALL': Icons.call_outlined,
  'SEND': Icons.inventory_2_outlined,
  'REQUEST': Icons.person_add_alt_outlined,
  'SAMPLE': Icons.card_giftcard_outlined,
  'BID': Icons.work_outline_rounded,
  'MESSAGE': Icons.chat_bubble_outline_rounded,
  'REVIEW': Icons.star_outline_rounded,
};

/// "Needs you today": one list, the first thing has the strong button.
class _Needs extends StatefulWidget {
  const _Needs({required this.home, required this.onNavigate});

  final SellerHomeAnswer home;
  final ValueChanged<String> onNavigate;

  @override
  State<_Needs> createState() => _NeedsState();
}

class _NeedsState extends State<_Needs> {
  static const int _shown = 5;
  bool _all = false;

  @override
  Widget build(BuildContext context) {
    final needs = widget.home.needs;
    // Without a live product no creator can be invited: that is a need too.
    final selling = widget.home.sellingNow;
    final sell = sellAgain(context, selling, widget.onNavigate);
    // "Nothing waits for you" is true only when the shop page is done too.
    final step = needs.isEmpty && sell == null ? widget.home.setup.next : null;
    final say = NeedSay(
      t: context.mv,
      bangla: context.bangla,
      money: context.taka,
      short: context.short,
      day: context.shortDate,
      weekday: context.weekday,
      time: context.moment,
      named: context.jobTitle,
    );
    final now = DateTime.now();
    return SlCard(
      key: const ValueKey<String>('home-needs'),
      title: context.mv('s.home.needs'),
      aside: needs.length > _shown
          ? SlLink(
              _all
                  ? context.mv('s.home.less')
                  : context.mv('s.home.allN', <String, Object?>{
                      'n': needs.length,
                    }),
              onPressed: () => setState(() => _all = !_all),
            )
          : null,
      children: <Widget>[
        if (sell != null)
          SlLine(
            key: const ValueKey<String>('need-selling'),
            lead: const SlMark(Icons.inventory_2_outlined),
            title: context.mv('s.ready.none'),
            sub: context.mv('s.ready.${selling.name}'),
            action: SlButton(
              context.mv(sell.label),
              tone: needs.isEmpty ? SlTone.main : SlTone.tint,
              onPressed: sell.go,
            ),
          ),
        if (needs.isNotEmpty)
          SlRows(
            children: <Widget>[
              for (final (i, need)
                  in (_all ? needs : needs.take(_shown)).indexed)
                () {
                  final words = needWords(need, say, now);
                  void open() => openNeed(context, need, widget.onNavigate);
                  return SlLine(
                    key: ValueKey<String>('need-${need.kind}'),
                    lead: need.photo != null
                        ? SlPicture(name: need.name ?? '', url: need.photo)
                        : SlMark(
                            _icons[need.kind] ?? Icons.circle_notifications,
                          ),
                    title: words.title,
                    sub: words.detail,
                    subColor: words.late ? badInk : null,
                    action: SlButton(
                      words.action,
                      tone: i == 0 ? SlTone.main : SlTone.tint,
                      onPressed: open,
                    ),
                  );
                }(),
            ],
          )
        else if (step != null)
          SlLine(
            lead: const SlMark(Icons.storefront_outlined),
            title: context.mv('s.set.go.${step.key}'),
            sub: context.mv('s.set.line.${step.key}'),
            action: SlButton.main(
              context.mv('s.shop.add'),
              onPressed: () => openShop(context, part: partOf(step.key)),
            ),
          )
        else if (sell == null)
          SlNothing(
            context.mv('s.home.nothing'),
            hint: context.mv('s.home.nothingHint'),
          ),
      ],
    );
  }
}

/// The navy card: what creators sold in 30 days and what it cost.
class _Sales extends StatelessWidget {
  const _Sales(this.totals);

  final HomeTotals? totals;

  @override
  Widget build(BuildContext context) {
    final sold = totals;
    return SlNavy(
      key: const ValueKey<String>('home-sales'),
      onTap: sold == null ? null : () => openAnalytics(context),
      children: <Widget>[
        Text(context.mv('s.home.sales'), style: SlNavy.soft),
        if (sold == null) ...<Widget>[
          Text(context.mv('s.home.noSales'), style: SlNavy.strong),
          Text(context.mv('s.home.noSalesHint'), style: SlNavy.soft),
        ] else ...<Widget>[
          Text(context.taka(sold.salesPaisa), style: SlNavy.sum),
          Text(
            context.mv('s.home.deliveredLine', <String, Object?>{
              'n': sold.delivered,
              'sum': context.taka(sold.commissionPaisa),
            }),
            style: SlNavy.soft.copyWith(color: Colors.white),
          ),
        ],
      ],
    );
  }
}

class _Creators extends StatelessWidget {
  const _Creators(this.creators, {required this.onAll});

  final List<CreatorModel> creators;
  final VoidCallback onAll;

  @override
  Widget build(BuildContext context) => SlCard(
    key: const ValueKey<String>('home-creators'),
    title: context.mv('s.home.creators'),
    aside: SlLink(context.mv('s.home.all'), onPressed: onAll),
    children: <Widget>[
      SlRows(
        children: <Widget>[
          for (final creator in creators.take(4))
            SlLine(
              lead: SlPicture(
                name: creator.name,
                url: creator.photo,
                niche: creator.niches.firstOrNull,
              ),
              title: creator.name,
              sub: onLine(context, creator),
              action: SlButton(
                context.mv('s.home.see'),
                onPressed: () => openCreator(context, creator.handle),
              ),
            ),
        ],
      ),
    ],
  );
}

/// "YouTube, 96K followers": where they post, and to how many.
String onLine(BuildContext context, CreatorModel creator) {
  final platform = platformLabel(creator.platform);
  final followers = creator.followers;
  return followers == null || followers == 0
      ? platform
      : context.mv('s.home.on', <String, Object?>{
          'platform': platform,
          'n': context.short(followers),
        });
}

// ------------------------------------------------------------------ a new shop ---

/// Home until the first four steps are done: one strong button at a time.
class _NewShop extends ConsumerStatefulWidget {
  const _NewShop({required this.home, required this.onNavigate});

  final SellerHomeAnswer home;
  final ValueChanged<String> onNavigate;

  @override
  ConsumerState<_NewShop> createState() => _NewShopState();
}

class _NewShopState extends ConsumerState<_NewShop> {
  bool _busy = false;
  Object? _error;

  Future<void> _ask() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await askForTick(ref);
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final home = widget.home;
    final page = pageStand(home);
    final main = mainStep(home);
    bool isDone(String key) =>
        key == 'shop_page' ? page == PageStand.done : home.steps[key] ?? false;
    final done = home.steps.keys.where(isDone).length;
    final fee = ref.watch(exampleFeeProvider).valueOrNull;
    return MvColumn(
      key: const ValueKey<String>('new-shop'),
      gap: slGap,
      children: <Widget>[
        Text(
          context.mv('s.new.welcome', <String, Object?>{'shop': home.shopName}),
          style: slTitle.copyWith(fontSize: 19),
        ),
        SlCard(
          children: <Widget>[
            Row(
              children: <Widget>[
                SlRing(
                  home.steps.isEmpty ? 0 : (done * 100) ~/ home.steps.length,
                  // Steps, not a percentage: the shop page has the only one.
                  label: context.digits('$done/${home.steps.length}'),
                ),
                const SizedBox(width: 11),
                Expanded(
                  child: Text(context.mv('s.new.short'), style: slTitle),
                ),
              ],
            ),
            const Divider(height: 1, color: slLine),
            if (_error != null) MvError(_error!),
            SlRows(
              children: <Widget>[
                for (final (i, key) in home.steps.keys.indexed)
                  _step(context, i, key, isDone(key), key == main, page),
              ],
            ),
          ],
        ),
        SlNavy(
          children: <Widget>[
            Text(
              context.mv('s.new.exampleShort', <String, Object?>{
                'price': context.taka(examplePricePaisa),
              }),
              style: SlNavy.strong,
            ),
            const SizedBox(height: 4),
            SlSum(
              context.mv('s.new.creatorPct', <String, Object?>{
                'pct': context.percent(exampleRateBps),
              }),
              context.taka(exampleEarnsPaisa),
              navy: true,
            ),
            if (fee != null) ...<Widget>[
              SlSum(context.mv('s.new.fee'), context.taka(fee), navy: true),
              SlSum(
                context.mv('s.new.keep'),
                context.taka(examplePricePaisa - exampleEarnsPaisa - fee),
                navy: true,
                strong: true,
              ),
            ],
          ],
        ),
        Text(
          context.mv('s.new.note'),
          textAlign: TextAlign.center,
          style: slHint,
        ),
      ],
    );
  }

  Widget _step(
    BuildContext context,
    int i,
    String key,
    bool done,
    bool main,
    PageStand page,
  ) {
    final home = widget.home;
    final now = home.sellingNow;
    // The step was done before, and its button is needed once more.
    final again = now != SellingState.live && (home.steps['product'] ?? false);
    final sell = sellAgain(context, now, widget.onNavigate);
    final hint = switch (key) {
      'account' =>
        home.setup.step('phone')?.done ?? false
            ? 's.new.accountHint'
            : 's.new.accountName',
      'shop_page' => switch (page) {
        PageStand.done => 's.new.shop_pageDone',
        PageStand.waiting => 's.new.waiting',
        PageStand.ask => 's.new.ask',
        _ => 's.new.shop_pageHint',
      },
      'product' when done && again => 's.ready.${now.name}',
      'product' => 's.new.productHint',
      _ when again => 's.ready.first',
      _ => home.invited > 0 ? 's.new.invitesN' : 's.new.invitesHint',
    };
    final words = key == 'shop_page' && page == PageStand.change
        ? home.setup.reason ?? context.mv('s.new.shop_pageHint')
        : context.mv(hint, <String, Object?>{
            'n': home.invited,
            'total': home.invitesWanted,
          });
    final (String label, VoidCallback go)? action = switch (key) {
      'product' when again && sell != null => (sell.label, sell.go),
      _ when done => null,
      'shop_page' when page == PageStand.ask => (
        's.set.go.blue_tick',
        () => unawaited(_ask()),
      ),
      'shop_page' when page == PageStand.waiting => null,
      'shop_page' => ('s.new.shop_pageGo', () => openShop(context)),
      'product' => ('s.home.post', () => openPost(context)),
      'invites' => ('s.new.invitesGo', () => widget.onNavigate('creators')),
      _ => null,
    };
    return Row(
      key: ValueKey<String>('step-$key'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        if (done)
          const DoneMark(done: true)
        else
          Container(
            width: 24,
            height: 24,
            alignment: Alignment.center,
            decoration: BoxDecoration(
              color: main ? slMain : const Color(0xFFE4E7EF),
              shape: BoxShape.circle,
            ),
            child: Text(
              context.digits(i + 1),
              textScaler: TextScaler.noScaling,
              style: slStrong.copyWith(
                fontSize: 13,
                color: main ? Colors.white : slInk,
              ),
            ),
          ),
        const SizedBox(width: 11),
        Expanded(
          child: MvColumn(
            gap: 8,
            children: <Widget>[
              Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(context.mv('s.new.$key'), style: slStrong),
                  Text(words, style: slHint),
                ],
              ),
              if (action != null && main)
                SlButton.main(
                  context.mv(action.$1),
                  key: ValueKey<String>('first-$key'),
                  big: true,
                  busy: _busy,
                  onPressed: action.$2,
                ),
            ],
          ),
        ),
      ],
    );
  }
}

/// Asks our team to look at the shop; Home and the shop page then say that it waits.
Future<void> askForTick(WidgetRef ref) async {
  await ref.read(networkRepositoryProvider).submitVerification();
  ref
    ..invalidate(sellerFirstProvider)
    ..invalidate(networkAccessProvider);
}
