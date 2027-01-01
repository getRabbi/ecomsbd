import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_error.dart';
import '../../data/billing/models.dart' show FeeView, Offer;
import '../../data/hire/explore.dart' show ChannelStat, shortlistsProvider;
import '../../data/hire/work.dart' show HireRow, hireListProvider;
import '../../data/market/market_v2.dart';
import '../../data/market/market_v2_api.dart';
import '../../data/network/features.dart';
import '../../data/seller/creators.dart';
import '../../data/seller/jobs.dart' show SellerHire;
import '../billing/fee_widgets.dart' show dealOffers;
import '../billing/plans_card.dart' show PlanSaveLine;
import '../hire/hire_screens.dart' show HireScreen;
import '../market_v2/creator_actions.dart';
import '../market_v2/creator_card.dart' show SaveMark;
import '../market_v2/creator_parts.dart';
import '../market_v2/mv_ui.dart';
import '../market_v2/profile_parts.dart'
    show IntroPoster, MvIconButton, MvWhenNear, ReviewBlock, openLink;
import '../market_v2/today.dart' show openTodayViewer, todaySeenProvider;
import 'creators_tab.dart' show goalName;
import 'seller_go.dart';
import 'seller_ui.dart';

const List<String> _badges = <String>[
  'VERIFIED_VIEWS',
  'TOP_RATED',
  'ON_TIME_PRO',
  'RISING',
  'LIVE_SELLER',
];

/// A creator's page as a shop sees it (`PhoneProfile`): who they are and what is measured,
/// what they did for this shop, and the offer: a paid job where both sides may (D9),
/// selling on commission everywhere else. Contact details are never shown.
class CreatorScreen extends ConsumerStatefulWidget {
  const CreatorScreen({
    required this.handle,
    this.goal,
    this.packageId,
    super.key,
  });

  final String handle;

  /// `sell` or the format the seller came for.
  final String? goal;

  /// The package it opens with (from a budget row or a Today card).
  final String? packageId;

  @override
  ConsumerState<CreatorScreen> createState() => _CreatorScreenState();
}

class _CreatorScreenState extends ConsumerState<CreatorScreen> {
  late String? _goal = widget.goal;
  final Set<String> _reported = <String>{};

  /// Reported from here: gone at once, and the next answer leaves it out.
  bool _introGone = false;

  // ------------------------------------------------------------- the paid job ---
  JobOffer? _offer;
  final TextEditingController _words = TextEditingController();
  final GlobalKey _productField = GlobalKey();
  final GlobalKey _consentField = GlobalKey();
  final GlobalKey _sentCard = GlobalKey();
  bool _more = false;
  bool _busy = false;
  Object? _error;

  /// The price became another one while it was sent: nothing was sent (D11).
  bool _changed = false;
  OfferLacks? _lacks;
  ({HireRow hire, int hours})? _sent;

  // -------------------------------------------------------- selling on commission ---
  String? _productId;

  @override
  void dispose() {
    _words.dispose();
    super.dispose();
  }

  void _set(JobOffer offer) => setState(() => _offer = offer);

  void _show(GlobalKey field) {
    final at = field.currentContext;
    if (at != null) {
      unawaited(
        Scrollable.ensureVisible(
          at,
          alignment: 0.3,
          duration: const Duration(milliseconds: 250),
        ),
      );
    }
  }

  Future<void> _share() async {
    await Clipboard.setData(
      ClipboardData(text: 'https://ecomsbd.com/@${widget.handle}'),
    );
    if (mounted) mvToast(context, context.mv('mv.p.shared'));
  }

  Future<void> _watch(TodayCard card) => openTodayViewer(
    context,
    cards: <TodayCard>[card],
    at: 0,
    onShow: (card) =>
        unawaited(ref.read(todaySeenProvider.notifier).mark(card.id)),
    actions: (context, card, close) => <Widget>[
      MvButton.main(context.mv('mv.today.profile'), onPressed: close),
    ],
    onReport: (card, reason) async {
      await ref.read(marketV2RepositoryProvider).reportToday(card.id, reason);
      if (mounted) setState(() => _reported.add(card.id));
    },
  );

  Future<void> _send(
    JobOffer offer,
    OfferQuote? quote,
    RatePackage pack,
    int days,
    OfferAsk ask,
  ) async {
    final lacks = missingIn(
      offer,
      quote,
      needsProduct: PackagePrice.of(pack.terms).plusCommission,
    );
    if (lacks != null) {
      if (lacks == OfferLacks.price) return;
      setState(() => _lacks = lacks);
      _show(lacks == OfferLacks.product ? _productField : _consentField);
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _changed = false;
      _lacks = null;
    });
    try {
      final hire = await ref
          .read(sellerFindRepositoryProvider)
          .send(
            offerBody(
              widget.handle,
              offer.copyWith(words: _words.text),
              quote!,
              days: days,
              now: DateTime.now(),
            ),
          );
      if (!mounted) return;
      ref
        ..invalidate(hireListProvider)
        ..invalidate(creatorPageProvider(widget.handle));
      setState(() => _sent = (hire: hire, hours: quote.acceptHours));
      WidgetsBinding.instance.addPostFrameCallback((_) => _show(_sentCard));
    } on Object catch (error) {
      if (!mounted) return;
      if (error is ApiError && error.details?['reason'] == 'quote_changed') {
        ref.invalidate(offerQuoteProvider(ask));
        setState(() => _changed = true);
      } else {
        setState(() => _error = error);
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(creatorPageProvider(widget.handle));
    final page = answer.valueOrNull;
    final me = ref.watch(authControllerProvider).profile;
    if (page == null || me == null) {
      return SellerPage(
        title: '@${widget.handle}',
        children: <Widget>[
          if (answer.hasError)
            MvError(
              answer.error!,
              onRetry: () => ref.invalidate(creatorPageProvider(widget.handle)),
            )
          else ...const <Widget>[MvWait(height: 230), MvWait(height: 260)],
        ],
      );
    }
    final channel = jsonMap(page['profile'] ?? page['channel']);
    final creator = CreatorModel.fromPage(page);
    final name = creator.firstName;
    // QA-11: a test creator has no public page; only the API's own word says so.
    final open = page['public_page'] != false;
    final subject = Subject(
      creator,
      saved:
          ref
              .watch(shortlistsProvider)
              .valueOrNull
              ?.any((list) => list.handles.contains(creator.handle)) ??
          false,
    );
    final packages = packagesOf(channel);
    // D9: a price or an order only where the shop, this person and the creator all may.
    final jobs = featureOpen(me, 'direct_hire') && me.can('hire.manage');
    final hiring = jobs && creator.hireOpen && packages.isNotEmpty;
    final wanted = packages.where((one) => one.format == _goal).toList()
      ..sort(
        (a, b) => (PackagePrice.of(a.terms).paisa ?? 0).compareTo(
          PackagePrice.of(b.terms).paisa ?? 0,
        ),
      );
    final start =
        packages.where((one) => one.id == widget.packageId).firstOrNull ??
        wanted.firstOrNull ??
        packages
            .where((p) => PackagePrice.of(p.terms).basis == PriceBasis.total)
            .firstOrNull;
    final today = ref
        .watch(todayProvider)
        .valueOrNull
        ?.cards
        .where(
          (card) =>
              !card.mine &&
              card.by.handle == widget.handle &&
              !_reported.contains(card.id),
        )
        .firstOrNull;
    final intro = _introGone ? null : page['intro'];
    final stats = channelStats(channel);
    final videos = jsonRows(channel['videos']);
    final together = WithShop.of(page['with_you']);
    final job = page['job'];
    final paid = hiring && start != null && _goal != sellGoal;
    final (offer: offerPart, :foot) = _sent != null
        ? (offer: _sentPart(context, name), foot: null)
        : paid
        ? _hirePart(context, creator, packages, start)
        : _sellPart(
            context,
            subject,
            closed: jobs && !hiring && _goal != null && _goal != sellGoal,
            hiring: hiring && start != null,
          );

    return SellerPage(
      key: const ValueKey<String>('creator-page'),
      title: creator.name,
      flush: true,
      foot: foot,
      onRefresh: () => ref.refresh(creatorPageProvider(widget.handle).future),
      action: Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          if (inviteGate(ref) == Gate.open)
            MvIconButton(
              key: const ValueKey<String>('profile-message'),
              icon: Icons.chat_bubble_outline_rounded,
              label: context.mv('mv.message'),
              onPressed: () => unawaited(
                openCreatorChat(
                  context,
                  ref,
                  handle: creator.handle,
                  name: name,
                ),
              ),
            ),
          if (open)
            MvIconButton(
              key: const ValueKey<String>('profile-share'),
              icon: Icons.ios_share_rounded,
              label: context.mv('mv.p.share'),
              onPressed: () => unawaited(_share()),
            ),
          SaveMark(subject, onPhoto: false),
        ],
      ),
      children: <Widget>[
        SizedBox(
          height: 230,
          child: Stack(
            fit: StackFit.expand,
            children: <Widget>[
              MvPhoto(
                name: creator.name,
                url: creator.photo,
                niche: creator.niches.firstOrNull,
                letter: 100,
              ),
              if (today != null)
                Positioned(
                  left: 12,
                  right: 12,
                  bottom: 12,
                  child: CreatorTodayChip(
                    card: today,
                    creator: creator,
                    onTap: () => unawaited(_watch(today)),
                  ),
                ),
            ],
          ),
        ),
        _who(context, page, channel, creator, open: open),
        if (together != null && together.orders > 0)
          _Together(name: name, of: together),
        if (job is Json)
          SlCard(
            key: const ValueKey<String>('open-job'),
            children: <Widget>[
              SlLine(
                title: context.mv('s.cp.job', <String, Object?>{'name': name}),
                sub: job['title'] as String?,
                action: SlButton(
                  context.mv('s.offer.follow'),
                  tone: SlTone.tint,
                  onPressed: opensSeller(
                    context,
                    () => HireScreen(hireId: '${job['id']}'),
                  ),
                ),
              ),
            ],
          ),
        ...offerPart,
        if (intro case {
          'youtube_id': final String youtubeId,
        } when IntroPoster.valid(youtubeId))
          MeetCreator(
            creator: creator,
            youtubeId: youtubeId,
            onReported: () => setState(() => _introGone = true),
          ),
        if (stats.isNotEmpty) _Channels(stats),
        if (videos.isNotEmpty)
          CreatorVideos(
            videos: videos,
            total: (channel['video_count'] as num?)?.toInt() ?? videos.length,
            handle: widget.handle,
            open: open,
          ),
        MvWhenNear(
          child: ReviewBlock(
            path:
                '/network/creators/${Uri.encodeComponent(widget.handle)}/reviews',
            title: context.mv('s.cp.say'),
          ),
        ),
        CreatorAbout(
          about: jsonMap(channel['about']),
          handle: widget.handle,
          open: open,
        ),
        MvWhenNear(child: AlsoLookAt(widget.handle, priced: jobs)),
      ],
    );
  }

  Widget _who(
    BuildContext context,
    Json page,
    Json channel,
    CreatorModel creator, {
    required bool open,
  }) {
    final availability = creatorAvailability(context, channel['availability']);
    final bio =
        (context.bangla
                ? page['bio_bn'] ?? page['bio_en']
                : page['bio_en'] ?? page['bio_bn'])
            as String?;
    final tags = <String>[
      for (final niche in creator.niches) context.niche(niche),
      for (final badge in jsonStrings(channel['badges']))
        if (_badges.contains(badge)) context.mv('hire.g.badge.$badge'),
    ];
    (String, String) share(String key, String of, String few) {
      final bps = (page['${key}_bps'] as num?)?.toInt();
      final band = page['${key}_of'] as String?;
      return bps == null
          ? (context.mv('s.find.new'), context.mv(few))
          : (
              context.percent(bps),
              band == null
                  ? ''
                  : context.mv(of, <String, Object?>{
                      'band': context.digits(band),
                    }),
            );
    }

    // Four measured things, each with what it was measured on; "New" where there is too
    // little (D10).
    final facts = <(String, (String, String))>[
      if (creator.views case final int views when views > 0)
        ('s.home.views', (context.short(views), context.mv('s.cp.recent'))),
      ('s.find.arrive', share('arrive', 's.cp.ofOrders', 's.cp.fewOrders')),
      ('s.home.onTime', share('on_time', 's.cp.ofJobs', 's.cp.fewJobs')),
      (
        'mv.x.row.rating',
        creator.reviews > 0 && creator.rating != null
            ? (
                context.digits(creator.rating),
                context.mv('mv.p.fact.reviews', <String, Object?>{
                  'n': creator.reviews,
                }),
              )
            : (context.mv('s.find.new'), context.mv('s.cp.noReviews')),
      ),
    ];
    return MvColumn(
      key: const ValueKey<String>('creator-who'),
      gap: 10,
      children: <Widget>[
        MvColumn(
          gap: 3,
          children: <Widget>[
            Wrap(
              spacing: 8,
              runSpacing: 4,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: <Widget>[
                Text(creator.name, style: slTitle.copyWith(fontSize: 22)),
                if (creator.verified)
                  SlPill(context.mv('mv.verified'), tone: SlPillTone.good),
              ],
            ),
            Text(
              <String>[
                '@${creator.handle}',
                ?creator.districts.firstOrNull,
                ?availability?.text,
              ].join(', '),
              style: slText.copyWith(color: slSoft),
            ),
          ],
        ),
        if (bio != null && bio.trim().isNotEmpty) Text(bio, style: slText),
        for (var i = 0; i < facts.length; i += 2)
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              for (final at in <int>[i, i + 1])
                Expanded(
                  child: at >= facts.length
                      ? const SizedBox.shrink()
                      : _fact(context, facts[at]),
                ),
            ],
          ),
        if (tags.isNotEmpty)
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: <Widget>[for (final tag in tags) SlPill(tag)],
          ),
        if (!open)
          Text(
            context.mv('mv.p.private'),
            key: const ValueKey<String>('private-page'),
            style: slHint,
          ),
      ],
    );
  }

  Widget _fact(BuildContext context, (String, (String, String)) fact) {
    final (label, (value, note)) = fact;
    return MergeSemantics(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(context.mv(label), style: slHint),
          Text(value, style: slStrong.copyWith(fontSize: 18)),
          if (note.isNotEmpty) Text(note, style: slHint.copyWith(fontSize: 12)),
        ],
      ),
    );
  }

  /// The total and the button, always in reach of the thumb (M5).
  Widget _bar(String name, String sum, Widget button) => Row(
    children: <Widget>[
      Expanded(
        child: MergeSemantics(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: <Widget>[
              Text(name, style: slHint),
              Text(
                sum,
                key: const ValueKey<String>('offer-total'),
                style: slStrong.copyWith(fontSize: 19),
              ),
            ],
          ),
        ),
      ),
      const SizedBox(width: 12),
      button,
    ],
  );

  // ------------------------------------------------------------- the paid job ---

  /// "2 changes, ready in 4 days", and how a package paid by views or clicks counts.
  String _packLine(BuildContext context, RatePackage pack, PackagePrice price) {
    final base = (pack.terms['base_paisa'] as num?)?.toInt() ?? 0;
    final cap = price.capPaisa ?? 0;
    Map<String, Object?> sum(int paisa) => <String, Object?>{
      'price': context.taka(paisa),
    };
    return <String>[
      platformLabel(pack.platform),
      if (price.basis == PriceBasis.delivery) context.mv('mv.p.onDelivery'),
      if (price.basis == PriceBasis.views && cap > 0)
        context.mv('mv.p.upTo', sum(cap)),
      if (price.basis == PriceBasis.clicks && cap > 0)
        context.mv('mv.p.upToClicks', sum(cap)),
      if (base > 0) context.mv('mv.p.plusBase', sum(base)),
      if (pack.revisions > 0)
        context.mv('mv.changes', <String, Object?>{'n': pack.revisions}),
      context.mv('s.offer.ready', <String, Object?>{'n': pack.deliveryDays}),
      if (price.plusCommission && price.basis != PriceBasis.delivery)
        context.mv('mv.p.plusCommission'),
    ].where((part) => part.isNotEmpty).join(', ');
  }

  String _packPrice(BuildContext context, PackagePrice price) => <String>[
    price.paisa == null
        ? context.mv('mv.p.commission')
        : context.taka(price.paisa!),
    if (price.basis != PriceBasis.total)
      context.mv(switch (price.basis) {
        PriceBasis.views => 'mv.p.per1000',
        PriceBasis.clicks => 'mv.p.perClick',
        _ => 'mv.p.perDelivery',
      }),
  ].join('\n');

  ({List<Widget> offer, Widget? foot}) _hirePart(
    BuildContext context,
    CreatorModel creator,
    List<RatePackage> packages,
    RatePackage start,
  ) {
    final name = creator.firstName;
    final named = <String, Object?>{'name': name};
    final offer = _offer ?? JobOffer(packageId: start.id);
    final pack =
        packages.where((one) => one.id == offer.packageId).firstOrNull ?? start;
    final price = PackagePrice.of(pack.terms);
    final total = price.basis == PriceBasis.total;
    // A commission has no price of its own: nothing is paid now.
    final nothingNow = price.basis == PriceBasis.delivery;
    final rushDays = pack.rushDays ?? 0;
    final rush = offer.rush && rushDays > 0;
    final days = rush ? rushDays : pack.deliveryDays;
    // Commission counts orders of one product: without one there is nothing to count.
    final needsProduct = price.plusCommission;
    final me = ref.watch(authControllerProvider).profile;
    final products = shopAccess(me).deals
        ? ref.watch(liveProductsProvider).valueOrNull ?? const <Json>[]
        : const <Json>[];
    final ask = (handle: widget.handle, packageId: pack.id, rush: rush);
    final quoted = ref.watch(offerQuoteProvider(ask));
    final quote = quoted.isLoading ? null : quoted.valueOrNull;
    final range = total
        ? ref
              .watch(
                priceRangeProvider((
                  format: pack.format,
                  platform: pack.platform,
                  handle: pack.platform == null ? null : widget.handle,
                  niche: pack.platform == null
                      ? creator.niches.firstOrNull
                      : null,
                )),
              )
              .valueOrNull
        : null;
    final fair = price.paisa == null ? null : fairMark(price.paisa!, range);
    final due = offer.draftDue ?? dhakaDay(DateTime.now(), days);
    final advance = quote != null && quote.direct && quote.maxAdvancePaisa > 0
        ? quote.part(offer.advanceBps)
        : 0;
    final sum = quote == null ? '' : context.taka(quote.totalPaisa);
    final payName = context.mv(
      nothingNow
          ? 's.offer.now'
          : total
          ? 's.find.payAll'
          : 'mv.p.totalMost',
    );
    void change(JobOffer next) => _set(next.copyWith(packageId: pack.id));

    final send = SlButton.main(
      context.mv('s.offer.send'),
      key: const ValueKey<String>('send-offer'),
      big: true,
      wide: false,
      busy: _busy,
      onPressed: quote == null
          ? null
          : () => unawaited(
              _send(
                offer.copyWith(packageId: pack.id, rush: rush),
                quote,
                pack,
                days,
                ask,
              ),
            ),
    );

    return (
      offer: <Widget>[
        SlCard(
          key: const ValueKey<String>('offer-packages'),
          title: context.mv('s.offer.what', named),
          children: <Widget>[
            for (final one in packages)
              SlPick(
                key: ValueKey<String>('pack-${one.id}'),
                title: one.title ?? goalName(context, one.format),
                sub: _packLine(context, one, PackagePrice.of(one.terms)),
                end: _packPrice(context, PackagePrice.of(one.terms)),
                on: one.id == pack.id,
                onTap: () {
                  _changed = false;
                  _set(offer.copyWith(packageId: one.id, rush: false));
                },
              ),
            if (rushDays > 0)
              SlCheck(
                context.mv('s.offer.rush', <String, Object?>{
                  'n': rushDays,
                  'sum': context.taka(pack.rushPaisa),
                }),
                key: const ValueKey<String>('offer-rush'),
                on: rush,
                onChanged: (on) => change(offer.copyWith(rush: on)),
              ),
          ],
        ),
        SlCard(
          key: const ValueKey<String>('offer-words'),
          children: <Widget>[
            if (products.isNotEmpty || needsProduct)
              SlSelect(
                key: _productField,
                name: context.mv('s.offer.product'),
                value: offer.productId ?? '',
                bad: _lacks == OfferLacks.product && offer.productId == null
                    ? context.mv('s.offer.needProduct')
                    : null,
                items: <(String, String)>[
                  (
                    '',
                    context.mv(
                      needsProduct ? 's.offer.pick' : 's.offer.noProduct',
                    ),
                  ),
                  for (final one in products)
                    ('${one['id']}', listingTitle(one, bangla: context.bangla)),
                ],
                onChanged: (id) => change(
                  offer.copyWith(productId: () => id.isEmpty ? null : id),
                ),
              ),
            SlField(
              key: const ValueKey<String>('offer-show'),
              controller: _words,
              name: context.mv('s.offer.show'),
              example: context.mv('s.offer.showHint'),
              lines: 3,
              maxLength: 2000,
            ),
            if (!_more)
              SlLink(
                context.mv('s.offer.more'),
                onPressed: () => setState(() => _more = true),
              )
            else
              SlLine(
                title: context.mv('hire.w.draftDue'),
                sub: context.fullDate(due),
                action: SlButton(
                  context.mv('s.set.edit'),
                  key: const ValueKey<String>('offer-due'),
                  onPressed: () async {
                    final now = DateTime.now();
                    final picked = await showDatePicker(
                      context: context,
                      initialDate: due,
                      firstDate: dhakaDay(now, 1),
                      lastDate: dhakaDay(now, 90),
                    );
                    if (picked != null && mounted) {
                      change(offer.copyWith(draftDue: picked));
                    }
                  },
                ),
              ),
          ],
        ),
        if (quote != null && quote.direct && quote.maxAdvancePaisa > 0)
          SlCard(
            key: const ValueKey<String>('offer-advance'),
            title: context.mv('s.offer.before'),
            children: <Widget>[
              Row(
                children: <Widget>[
                  for (final (i, bps) in offerAdvances.indexed) ...<Widget>[
                    if (i > 0) const SizedBox(width: 8),
                    Expanded(
                      child: _Advance(
                        bps == 0
                            ? context.mv('s.offer.nothing')
                            : context.taka(quote.part(bps)),
                        on: offer.advanceBps == bps,
                        onTap: () => change(offer.copyWith(advanceBps: bps)),
                      ),
                    ),
                  ],
                ],
              ),
            ],
          ),
        SlCard(
          key: const ValueKey<String>('offer-sums'),
          children: <Widget>[
            if (quoted.hasError && !quoted.isLoading)
              MvError(
                quoted.error!,
                onRetry: () => ref.invalidate(offerQuoteProvider(ask)),
              )
            else if (quote == null)
              const MvWait(height: 122)
            else ...<Widget>[
              SlSum(
                context.mv(
                  total || nothingNow ? 'mv.p.gets' : 'mv.p.getsMost',
                  named,
                ),
                nothingNow
                    ? context.mv('mv.p.commission')
                    : context.taka(quote.fundingPaisa),
              ),
              if (!nothingNow)
                SlSum(
                  context.mv('mv.p.fee', <String, Object?>{
                    'pct': context.percent(quote.feeBps),
                  }),
                  context.taka(quote.feeGrossPaisa),
                ),
              if (quote.discountPaisa > 0)
                SlSum(
                  Offer.maybe(
                        quote.json['promotion'],
                      )?.name(bangla: context.bangla) ??
                      context.mv('mv.p.offer'),
                  '−${context.taka(quote.discountPaisa)}',
                ),
              SlSum(payName, sum, strong: true),
              if (quote.fundingPaisa > 0)
                PlanSaveLine(view: FeeView.fromHireQuote(quote.json)),
              if (fair != null && range != null)
                Text(
                  '${context.mv(fair.word)}. ${context.mv('s.offer.usual', <String, Object?>{
                    'low': context.taka(range.lowPaisa!), //
                    'high': context.taka(range.highPaisa!),
                  })}',
                  key: const ValueKey<String>('fair-price'),
                  style: slHint,
                ),
              if (quote.held)
                Text(context.mv('hire.w.protection.ESCROW'), style: slHint),
              if (quote.direct) ...<Widget>[
                Text(context.mv('s.offer.direct', named), style: slHint),
                SlCheck(
                  context.mv('s.offer.consent'),
                  key: _consentField,
                  on: offer.consent,
                  bad: _lacks == OfferLacks.consent && !offer.consent
                      ? context.mv('s.offer.needConsent')
                      : null,
                  onChanged: (on) => change(offer.copyWith(consent: on)),
                ),
              ],
            ],
          ],
        ),
        if (quote != null)
          SlCard(
            key: const ValueKey<String>('offer-steps'),
            children: <Widget>[
              for (final (at, what) in <(String, String)>[
                (
                  context.mv('s.offer.yes', named),
                  quote.held && quote.totalPaisa > 0
                      ? context.mv('s.offer.held', <String, Object?>{
                          'sum': sum,
                        })
                      : advance > 0
                      ? context.mv('s.offer.advance', <String, Object?>{
                          'sum': context.taka(advance),
                          'name': name,
                        })
                      : context.mv('s.offer.starts', named),
                ),
                (
                  context.shortDate(due),
                  <String>[
                    context.mv('s.offer.draft', <String, Object?>{
                      'n': context.digits(quote.reviewHours),
                    }),
                    if (pack.revisions > 0)
                      context.mv('s.offer.free', <String, Object?>{
                        'n': pack.revisions,
                      }),
                  ].join(' '),
                ),
                (
                  context.mv('s.offer.approve'),
                  context.mv(
                    filesOnly(pack.format) ? 's.offer.files' : 's.offer.posts',
                    named,
                  ),
                ),
                (
                  context.mv('s.offer.after'),
                  nothingNow
                      ? context.mv('mv.p.onDelivery')
                      : quote.held
                      ? context.mv('s.offer.partnerPays', named)
                      : context.mv(
                          total ? 's.offer.rest' : 's.offer.restMost',
                          <String, Object?>{
                            'sum': context.taka(quote.fundingPaisa - advance),
                            'name': name,
                          },
                        ),
                ),
              ])
                MvColumn(
                  gap: 1,
                  children: <Widget>[
                    Text(at, style: slStrong),
                    Text(what, style: slHint),
                  ],
                ),
            ],
          ),
        if (quote != null && quote.fundingPaisa > 0)
          ...dealOffers(
            locked: Offer.maybe(quote.json['locked']),
            context: <String, dynamic>{
              'place': 'DEAL',
              'deal_type': 'HIRE',
              'amount_paisa': quote.fundingPaisa,
            },
            onChanged: () => ref.invalidate(offerQuoteProvider(ask)),
          ),
        if (quote?.problem case final String problem)
          SlNote(
            context.maybe('hire.w.problem.$problem') ??
                context.mv('s.offer.closed', named),
            tone: SlNoteTone.bad,
          ),
        if (_changed)
          SlNote(
            quote == null
                ? context.mv('s.offer.changing')
                : context.mv('s.offer.changed', <String, Object?>{'sum': sum}),
            key: const ValueKey<String>('quote-changed'),
            tone: SlNoteTone.wait,
          ),
        if (_error != null) MvError(_error!),
        SlLink(
          context.mv('s.offer.orSell', named),
          key: const ValueKey<String>('to-sell'),
          onPressed: () => setState(() => _goal = sellGoal),
        ),
      ],
      foot: quote?.problem != null ? null : _bar(payName, sum, send),
    );
  }

  List<Widget> _sentPart(BuildContext context, String name) {
    final (:hire, :hours) = _sent!;
    final until = hire.when('respond_by');
    return <Widget>[
      SlCard(
        key: _sentCard,
        children: <Widget>[
          const Align(
            alignment: AlignmentDirectional.centerStart,
            child: DoneMark(done: true),
          ),
          Semantics(
            liveRegion: true,
            child: Text(
              context.mv('s.offer.sent', <String, Object?>{'name': name}),
              key: const ValueKey<String>('offer-sent'),
              style: slTitle,
            ),
          ),
          Text(
            until != null
                ? context.mv('s.offer.until', <String, Object?>{
                    'when': context.moment(until),
                  })
                : context.mv('s.offer.hours', <String, Object?>{
                    'n': context.digits(hours),
                  }),
            style: slText,
          ),
          SlButton.main(
            context.mv('s.offer.follow'),
            key: const ValueKey<String>('follow-job'),
            big: true,
            onPressed: opensSeller(context, () => HireScreen(hireId: hire.id)),
          ),
        ],
      ),
    ];
  }

  // -------------------------------------------------------- selling on commission ---

  ({List<Widget> offer, Widget? foot}) _sellPart(
    BuildContext context,
    Subject subject, {
    required bool closed,
    required bool hiring,
  }) {
    final name = <String, Object?>{'name': subject.creator.firstName};
    final deals = shopAccess(ref.watch(authControllerProvider).profile).deals;
    final answer = deals ? ref.watch(liveProductsProvider) : null;
    final products = answer?.valueOrNull ?? const <Json>[];
    final product =
        products.where((one) => one['id'] == _productId).firstOrNull ??
        products.firstOrNull;
    final pays = product == null ? null : context.taka(productPays(product));
    final own = Subject(
      subject.creator,
      where: subject.where,
      listingId: product?['id'] as String?,
      saved: subject.saved,
    );
    final nothing =
        inviteGate(ref) == Gate.open &&
        (answer?.hasValue ?? false) &&
        products.isEmpty;
    final problem = ref.watch(creatorActionsProvider).problems[subject.handle];
    return (
      offer: <Widget>[
        SlCard(
          key: const ValueKey<String>('sell-offer'),
          title: context.mv('s.offer.sellTitle', name),
          children: <Widget>[
            if (closed) Text(context.mv('s.offer.closed', name), style: slHint),
            Text(context.mv('s.offer.sellBody', name), style: slText),
            if (products.isNotEmpty)
              SlSelect(
                name: context.mv('s.offer.product'),
                value: '${product!['id']}',
                items: <(String, String)>[
                  for (final one in products)
                    ('${one['id']}', listingTitle(one, bangla: context.bangla)),
                ],
                onChanged: (id) => setState(() => _productId = id),
              )
            else if (nothing) ...<Widget>[
              Text(context.mv('mv.i.none', name), style: slHint),
              SlButton.main(
                context.mv('s.work.post'),
                big: true,
                onPressed: () => openPost(context),
              ),
            ],
            if (pays != null) ...<Widget>[
              SlSum(context.mv('s.offer.earns', name), pays, strong: true),
              Text(context.mv('s.offer.sellFee'), style: slHint),
            ],
            if (problem != null) MvError(problem),
            if (hiring)
              SlLink(
                context.mv('s.offer.orHire', name),
                key: const ValueKey<String>('to-hire'),
                onPressed: () => setState(() => _goal = null),
              ),
          ],
        ),
      ],
      foot: nothing
          ? null
          : pays == null
          ? SizedBox(width: double.infinity, child: InviteButton(own))
          : _bar(context.mv('s.find.each'), pays, InviteButton(own)),
    );
  }
}

/// One of the three shares paid before the work starts.
class _Advance extends StatelessWidget {
  const _Advance(this.label, {required this.on, required this.onTap});

  final String label;
  final bool on;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    checked: on,
    inMutuallyExclusiveGroup: true,
    child: Material(
      color: on ? slTint : Colors.white,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(11),
        side: BorderSide(color: on ? slMain : slLine, width: on ? 1.6 : 1),
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 46),
          child: Center(
            child: Padding(
              padding: const EdgeInsets.all(4),
              child: Text(label, textAlign: TextAlign.center, style: slStrong),
            ),
          ),
        ),
      ),
    ),
  );
}

/// What they did for this shop in the last days, from its own orders.
class _Together extends StatelessWidget {
  const _Together({required this.name, required this.of});

  final String name;
  final WithShop of;

  @override
  Widget build(BuildContext context) {
    final days = context.digits(of.days);
    return SlNote(
      <String>[
        if (of.delivered > 0)
          context.mv('s.cp.brought', <String, Object?>{
            'n': context.digits(of.delivered),
            'days': days,
            'sum': context.taka(of.salesPaisa),
          })
        else
          context.mv('s.cp.onWay', <String, Object?>{
            'n': context.digits(of.orders),
            'days': days,
          }),
        if (of.commissionPaisa > 0)
          context.mv('s.cp.earned', <String, Object?>{
            'name': name,
            'sum': context.taka(of.commissionPaisa),
          }),
        if (of.returned > 0)
          context.mv('s.cp.backN', <String, Object?>{
            'n': context.digits(of.returned),
            'all': context.digits(of.finished),
          }),
      ].join(' '),
      key: const ValueKey<String>('with-you'),
      tone: SlNoteTone.good,
    );
  }
}

/// Each channel and who checked its numbers, as a list (M4).
class _Channels extends StatelessWidget {
  const _Channels(this.stats);

  final List<ChannelStat> stats;

  @override
  Widget build(BuildContext context) => SlCard(
    key: const ValueKey<String>('creator-channels'),
    title: context.mv('mv.p.channels'),
    children: <Widget>[
      SlRows(
        children: <Widget>[for (final stat in stats) _channel(context, stat)],
      ),
    ],
  );

  Widget _channel(BuildContext context, ChannelStat stat) {
    final label = platformLabel(stat.platform);
    final name = label.isEmpty ? stat.platform : label;
    final source = sourceKey(stat);
    final readAt = DateTime.tryParse('${stat.readAt}');
    final url = stat.url;
    return MvColumn(
      gap: 6,
      children: <Widget>[
        Row(
          children: <Widget>[
            Expanded(child: Text(name, style: slStrong)),
            if (url != null && url.isNotEmpty)
              MvIconButton(
                icon: Icons.open_in_new_rounded,
                label: context.mv('mv.p.openChannel', <String, Object?>{
                  'platform': name,
                }),
                onPressed: () => unawaited(openLink(url)),
              ),
          ],
        ),
        for (final (key, value) in <(String, String?)>[
          (
            'mv.x.row.followers',
            stat.followers == null ? null : context.short(stat.followers!),
          ),
          (
            's.home.views',
            stat.medianViews == null ? null : context.short(stat.medianViews!),
          ),
          (
            'mv.x.row.engagement',
            stat.engagementBps == null
                ? null
                : context.percent(stat.engagementBps!),
          ),
        ])
          SlSum(context.mv(key), value ?? context.mv('mv.x.unknown')),
        SlPill(
          context.mv(source, <String, Object?>{
            'date': readAt == null ? '' : context.shortDate(readAt),
          }),
          tone: source == 'mv.p.src.told' ? SlPillTone.plain : SlPillTone.good,
        ),
      ],
    );
  }
}
