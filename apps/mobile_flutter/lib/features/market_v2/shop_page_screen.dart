import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/billing/billing_providers.dart';
import '../../data/billing/models.dart' show percentOfBps;
import '../../data/hire/work.dart';
import '../../data/market/deals.dart';
import '../../data/market/market_v2.dart';
import '../../data/market/market_v2_api.dart';
import '../../data/network/features.dart';
import '../../data/network/network_access.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../hire/hire_page.dart' show HirePage;
import '../hire/opportunity_screens.dart';
import '../market_deals/deal_inbox.dart';
import '../market_trust/trust_views.dart' show SellerTrustScreen;
import '../network/network_widgets.dart' show askForAccess;
import 'deal_cards.dart';
import 'mv_ui.dart';
import 'profile_parts.dart';

/// A shop as a creator sees it: who they are, what is open and what it pays, whether they pay
/// on time, whether parcels arrive, what creators say. A part without data is not drawn (D1);
/// sums and exact rates of other people are never shown (D2). Without a [shopId] it is the
/// shop's own look at the same page, where nothing can be pressed.
class ShopPageScreen extends ConsumerStatefulWidget {
  const ShopPageScreen({this.shopId, super.key});

  final String? shopId;

  bool get preview => shopId == null;

  @override
  ConsumerState<ShopPageScreen> createState() => _ShopPageScreenState();
}

class _ShopPageScreenState extends ConsumerState<ShopPageScreen> {
  bool _busy = false;
  Object? _error;

  Future<void> _run(Future<void> Function() work) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await work();
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _follow(ShopPage shop) => _run(() async {
    await ref
        .read(networkRepositoryProvider)
        .follow(shop.id, on: !shop.following);
    if (!mounted) return;
    ref
      ..invalidate(shopPageProvider(widget.shopId))
      ..invalidate(brandsProvider)
      ..invalidate(profileViewsProvider);
    await ref.read(shopPageProvider(widget.shopId).future);
  });

  /// A chat is about a deal; without an open one, the chats already there.
  Future<void> _ask(ShopPage shop) => _run(() async {
    final best = shop.bestDeal;
    final thread = best == null
        ? null
        : await ref.read(dealsRepositoryProvider).openThread(best.id);
    if (!mounted) return;
    unawaited(
      openMv<void>(
        context,
        thread == null
            ? HirePage(
                title: context.tr('deal.seller.inbox'),
                children: const <Widget>[DealInboxList()],
              )
            : ThreadScreen(threadId: thread),
      ),
    );
  });

  /// Asking needs a verified Studio, as taking a deal does.
  Widget _askButton(ShopPage shop, String label, {Key? key}) {
    if (widget.preview) return MvButton(context.mv(label), onPressed: null);
    final gate = creatorGate(ref.watch(authControllerProvider).profile);
    if (gate == Gate.pending) {
      return MvButton(context.tr('net.pending'), onPressed: null);
    }
    if (gate != Gate.open) {
      return MvButton(
        context.tr('net.verify'),
        onPressed: () => unawaited(askForAccess(context, ref)),
      );
    }
    return MvButton(
      context.mv(label),
      key: key,
      onPressed: _busy ? null : () => unawaited(_ask(shop)),
    );
  }

  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(shopPageProvider(widget.shopId));
    final shop = answer.valueOrNull;
    // The page is a creator's: purple, also when the shop looks at itself.
    return MvSideScope(
      side: MvSide.creator,
      child: Builder(
        builder: (context) => shop == null
            ? HirePage(
                title: context.tr('net.brands'),
                children: <Widget>[
                  if (answer.hasError)
                    MvError(
                      answer.error!,
                      onRetry: () =>
                          ref.invalidate(shopPageProvider(widget.shopId)),
                    )
                  else
                    const Center(child: EcomsLogoLoader(size: 72)),
                ],
              )
            : _page(context, shop),
      ),
    );
  }

  Widget _page(BuildContext context, ShopPage shop) {
    final preview = widget.preview;
    final best = shop.bestDeal;
    final strip = shop.paymentStrip;
    final onTime = strip.where((paid) => paid).length;
    final kind = context.shopKind(shop.category);
    final rated = shop.rating != null && shop.reviews > 0;
    final band = shop.deliveredBand;
    final of = <String, Object?>{'n': onTime, 'total': strip.length};
    return ProfileFrame(
      key: const ValueKey<String>('shop-page'),
      title: shop.name,
      head: _head(context, shop, kind: kind, onTime: onTime, rated: rated),
      sections: <MvSection>[
        MvSection(
          'deals',
          context.mv('mv.sp.nav.deals'),
          _deals(context, shop),
        ),
        if (strip.isNotEmpty)
          MvSection(
            'pay',
            context.mv('mv.sp.nav.pay'),
            MvPanel(
              key: const ValueKey<String>('shop-strip'),
              children: <Widget>[
                MvHead(
                  context.mv('mv.sp.pay'),
                  sub: context.mv('mv.sp.last', <String, Object?>{
                    'n': strip.length,
                  }),
                ),
                Semantics(
                  label: context.mv('mv.sp.payLine', of),
                  child: ExcludeSemantics(child: _PayStrip(strip)),
                ),
                Wrap(
                  spacing: 16,
                  runSpacing: 4,
                  children: <Widget>[
                    _legend(
                      context.mv('mv.sp.paid'),
                      Icons.check_rounded,
                      EcomsbdColors.goodInk,
                    ),
                    if (onTime < strip.length)
                      _legend(
                        context.mv('mv.sp.late'),
                        Icons.schedule_rounded,
                        EcomsbdColors.amber,
                      ),
                  ],
                ),
                Text(context.mv('mv.sp.payLine', of), style: mvSoft),
              ],
            ),
          ),
        if (band != null)
          MvSection(
            'delivery',
            context.mv('mv.sp.nav.delivery'),
            MvPanel(
              children: <Widget>[
                MvHead(context.mv('mv.sp.delivery')),
                _bigLine(context.digits(band), context.mv('mv.sp.band')),
                MvNote(context.mv('mv.sp.bandNote')),
              ],
            ),
          ),
        MvSection(
          'reviews',
          context.mv('mv.p.reviews'),
          preview
              ? MvPanel(
                  children: <Widget>[
                    MvHead(context.mv('mv.sp.reviewsTitle')),
                    if (rated) ...<Widget>[
                      _bigLine(
                        context.digits(shop.rating),
                        context.mv('mv.sp.reviews', <String, Object?>{
                          'n': shop.reviews,
                        }),
                      ),
                      MvLink(
                        context.mv('mv.sp.previewReviews'),
                        onPressed: opens(
                          context,
                          () => const SellerTrustScreen(),
                        ),
                      ),
                    ] else
                      Text(context.mv('mv.sp.noReviews'), style: mvSoft),
                  ],
                )
              : MvWhenNear(
                  child: ReviewBlock(
                    path:
                        '/network/brands/${Uri.encodeComponent(shop.id)}/reviews',
                    title: context.mv('mv.sp.reviewsTitle'),
                    none: 'mv.sp.noReviews',
                  ),
                ),
        ),
        if (kind != null ||
            shop.city != null ||
            shop.facebook != null ||
            shop.website != null)
          MvSection(
            'about',
            context.mv('mv.p.about'),
            _about(context, shop, kind),
          ),
      ],
      tail: <Widget>[if (best != null) _best(context, shop, best)],
      bar: best == null
          ? null
          : PriceBar(
              name: best.title(bangla: context.bangla),
              price: best.perDeliveredPaisa > 0
                  ? context.taka(best.perDeliveredPaisa)
                  : null,
              priceNote: context.mv('mv.h.perDelivery'),
              good: true,
              button: TakeButton(best, preview: preview),
            ),
    );
  }

  List<Widget> _head(
    BuildContext context,
    ShopPage shop, {
    required String? kind,
    required int onTime,
    required bool rated,
  }) {
    final about = shop.about(bangla: context.bangla);
    final since = shop.since;
    final strip = shop.paymentStrip;
    final place = <String>[?kind, ?shop.city].join(', ');
    // Creators only ever see verified shops; the shop itself sees where it stands.
    final verified =
        !widget.preview ||
        ref.watch(authControllerProvider).profile?.networkStatus == 'APPROVED';
    final badges = shop.badges.isEmpty && shop.paysOnTime
        ? const <String>['PAYS_ON_TIME']
        : shop.badges;
    return <Widget>[
      if (widget.preview) MvNote(context.mv('mv.sp.preview')),
      SizedBox(
        height: 192,
        child: Stack(
          children: <Widget>[
            Positioned(
              left: 0,
              right: 0,
              top: 0,
              height: 150,
              child: ClipRRect(
                borderRadius: const BorderRadius.all(Radius.circular(18)),
                child: shop.coverUrl == null
                    ? const DecoratedBox(
                        decoration: BoxDecoration(
                          gradient: LinearGradient(
                            colors: <Color>[
                              EcomsbdColors.navyMid,
                              EcomsbdColors.studioInk,
                            ],
                          ),
                        ),
                      )
                    : MvPhoto(name: shop.name, url: shop.coverUrl),
              ),
            ),
            Positioned(
              left: 14,
              bottom: 0,
              child: DecoratedBox(
                decoration: BoxDecoration(
                  borderRadius: const BorderRadius.all(Radius.circular(20)),
                  border: Border.all(color: Colors.white, width: 4),
                ),
                child: ClipRRect(
                  borderRadius: const BorderRadius.all(Radius.circular(16)),
                  child: SizedBox.square(
                    dimension: 84,
                    child: MvPhoto(
                      name: shop.name,
                      url: shop.logoUrl,
                      niche: shop.category,
                      letter: 36,
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
      Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Semantics(
            header: true,
            child: MvName(
              shop.name,
              verified: verified,
              style: EcomsbdType.pageTitle.copyWith(color: EcomsbdColors.ink),
              maxLines: 3,
            ),
          ),
          const SizedBox(height: 3),
          Text(
            <String>[
              if (place.isNotEmpty) place,
              if (since != null)
                context.mv('mv.sp.since', <String, Object?>{
                  'month': context.month(since),
                }),
            ].join(' · '),
            style: mvSoft,
          ),
        ],
      ),
      MvButtonRow(
        children: <Widget>[
          MvButton(
            context.mv(shop.following ? 'mv.following' : 'mv.follow'),
            key: const ValueKey<String>('shop-follow'),
            pressed: shop.following,
            onPressed: widget.preview || _busy
                ? null
                : () => unawaited(_follow(shop)),
          ),
          _askButton(
            shop,
            'mv.message',
            key: const ValueKey<String>('shop-message'),
          ),
        ],
      ),
      if (_error != null) MvError(_error!),
      if (about != null) Text(about, style: mvBody),
      if (badges.isNotEmpty)
        MvTags(
          good: <String>[
            for (final code in badges)
              ?switch (code) {
                'PAYS_ON_TIME' => context.mv('mv.paysOnTime'),
                'FAST_REPLY' => context.mv('mv.repliesFast'),
                _ => context.maybe('trust.badge.$code'),
              },
          ],
        ),
      if (rated || strip.isNotEmpty || shop.deliveredBand != null)
        MvFacts(<(String, String)>[
          if (rated)
            (
              '★ ${context.digits(shop.rating)}',
              context.mv('mv.sp.reviews', <String, Object?>{'n': shop.reviews}),
            ),
          if (strip.isNotEmpty)
            (
              context.mv('mv.sp.of', <String, Object?>{
                'n': onTime,
                'total': strip.length,
              }),
              context.mv('mv.sp.onTime'),
            ),
          if (shop.deliveredBand case final String band)
            (context.digits(band), context.mv('mv.sp.band')),
        ]),
    ];
  }

  Widget _deals(BuildContext context, ShopPage shop) {
    final deals = shop.deals;
    final briefs = shop.campaigns;
    final open = deals.length + briefs.length;
    final paidWork = !widget.preview && ref.watch(creatorHireProvider);
    return MvPanel(
      children: <Widget>[
        MvHead(
          context.mv('mv.sp.deals'),
          sub: open == 0
              ? null
              : context.mv('mv.sp.open', <String, Object?>{'n': open}),
        ),
        if (open == 0) Text(context.mv('mv.sp.none'), style: mvSoft),
        for (final deal in deals)
          _Offer(
            key: ValueKey<String>('shop-deal-${deal.id}'),
            title: deal.title(bangla: context.bangla),
            note: context.mv('mv.sp.share'),
            url: deal.imageUrl,
            niche: deal.category,
            pay: deal.perDeliveredPaisa,
            button: TakeButton(deal, preview: widget.preview),
          ),
        for (final brief in briefs)
          _Offer(
            title: '${brief['title'] ?? ''}',
            note: context.mv('mv.sp.brief'),
            url: null,
            niche: brief['category'] as String?,
            pay: 0,
            button: paidWork
                ? MvButton(
                    context.mv('mv.w.invite.cta'),
                    onPressed: opens(
                      context,
                      () => OpportunityScreen(campaignId: '${brief['id']}'),
                    ),
                  )
                : null,
          ),
      ],
    );
  }

  Widget _about(BuildContext context, ShopPage shop, String? kind) => MvPanel(
    children: <Widget>[
      MvHead(context.mv('mv.sp.about')),
      if (kind != null || shop.city != null)
        MvAboutRows(<(String, String)>[
          if (kind != null) (context.mv('mv.sp.sells'), kind),
          if (shop.city case final String city)
            (context.mv('mv.sp.city'), city),
        ]),
      for (final (label, url) in <(String, String?)>[
        ('mv.sp.facebook', shop.facebook),
        ('mv.sp.website', shop.website),
      ])
        if (url != null && url.isNotEmpty)
          MvButton(
            context.mv(label),
            onPressed: () => unawaited(openLink(url)),
          ),
    ],
  );

  Widget _best(BuildContext context, ShopPage shop, DealCard best) {
    final pay = best.perDeliveredPaisa;
    final payout =
        ref.watch(publicPricingProvider).valueOrNull?.payoutFeeBps ?? 0;
    return MvPanel(
      key: const ValueKey<String>('shop-best'),
      children: <Widget>[
        Text(context.mv('mv.sp.best'), style: mvSoft),
        MvHead(best.title(bangla: context.bangla)),
        if (pay > 0) ...<Widget>[
          PayLine(pay),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
            decoration: const BoxDecoration(
              color: EcomsbdColors.goodSoft,
              borderRadius: BorderRadius.all(Radius.circular(12)),
            ),
            child: Text(
              payout > 0
                  ? context.mv('mv.sp.noFeePayout', <String, Object?>{
                      'payout': context.digits(percentOfBps(payout)),
                    })
                  : context.mv('mv.sp.noFee', <String, Object?>{
                      'amount': context.taka(pay),
                    }),
              style: mvBody.copyWith(color: EcomsbdColors.goodInk),
            ),
          ),
        ],
        TakeButton(best, preview: widget.preview),
        _askButton(shop, 'mv.sp.ask', key: const ValueKey<String>('shop-ask')),
      ],
    );
  }

  Widget _bigLine(String value, String words) => Text.rich(
    TextSpan(
      children: <InlineSpan>[
        TextSpan(
          text: value,
          style: EcomsbdType.pageTitle.copyWith(color: EcomsbdColors.ink),
        ),
        TextSpan(text: ' $words'),
      ],
    ),
    style: mvBody,
  );

  Widget _legend(String words, IconData icon, Color color) => Row(
    mainAxisSize: MainAxisSize.min,
    children: <Widget>[
      Icon(icon, size: 17, color: color),
      const SizedBox(width: 5),
      Text(words, style: mvSoft),
    ],
  );
}

/// The last weekly statements, six in a row; late ones have another mark, not only a colour.
class _PayStrip extends StatelessWidget {
  const _PayStrip(this.strip);

  static const int _perRow = 6;

  final List<bool> strip;

  @override
  Widget build(BuildContext context) => MvColumn(
    gap: 6,
    children: <Widget>[
      for (var i = 0; i < strip.length; i += _perRow)
        Row(
          children: <Widget>[
            for (var j = i; j < i + _perRow; j += 1) ...<Widget>[
              if (j > i) const SizedBox(width: 6),
              Expanded(
                child: j >= strip.length
                    ? const SizedBox.shrink()
                    : Container(
                        height: 42,
                        decoration: BoxDecoration(
                          color: strip[j]
                              ? EcomsbdColors.goodSoft
                              : const Color(0xFFFFF3DC),
                          borderRadius: const BorderRadius.all(
                            Radius.circular(9),
                          ),
                        ),
                        child: Icon(
                          strip[j]
                              ? Icons.check_rounded
                              : Icons.schedule_rounded,
                          size: 20,
                          color: strip[j]
                              ? EcomsbdColors.goodInk
                              : EcomsbdColors.amber,
                        ),
                      ),
              ),
            ],
          ],
        ),
    ],
  );
}

/// An open deal or a paid brief of the shop.
class _Offer extends StatelessWidget {
  const _Offer({
    required this.title,
    required this.note,
    required this.url,
    required this.niche,
    required this.pay,
    required this.button,
    super.key,
  });

  final String title;
  final String note;
  final String? url;
  final String? niche;
  final int pay;
  final Widget? button;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(12),
    decoration: BoxDecoration(
      border: Border.all(color: const Color(0xFFDCE3EA)),
      borderRadius: const BorderRadius.all(Radius.circular(12)),
    ),
    child: MvColumn(
      gap: 10,
      children: <Widget>[
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            MvThumb(name: title, url: url, niche: niche),
            const SizedBox(width: 11),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(title, style: mvStrong),
                  Text(note, style: mvSoft.copyWith(fontSize: 13)),
                ],
              ),
            ),
          ],
        ),
        if (pay > 0) PayLine(pay),
        ?button,
      ],
    ),
  );
}
