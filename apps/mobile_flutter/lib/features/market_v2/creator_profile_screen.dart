import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/env.dart';
import '../../data/hire/explore.dart';
import '../../data/market/market_v2.dart';
import '../../data/market/market_v2_api.dart';
import '../../data/network/features.dart';
import '../../design/tokens.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../hire/hire_page.dart' show HirePage;
import '../market_deals/deal_video.dart';
import 'creator_actions.dart';
import 'creator_card.dart';
import 'mv_ui.dart';
import 'profile_parts.dart';
import 'today.dart';

const List<String> _badges = <String>[
  'VERIFIED_VIEWS',
  'TOP_RATED',
  'ON_TIME_PRO',
  'RISING',
  'LIVE_SELLER',
];

/// A creator as a shop sees them, on one page: who they are, each channel with who checked
/// its numbers, the rates, the videos, the reviews, what their work brought, and the price of
/// the picked package with the fee in it. A part without data is not drawn (D1). Contact
/// details are never shown.
class CreatorProfileScreen extends ConsumerStatefulWidget {
  const CreatorProfileScreen({required this.handle, this.packageId, super.key});

  final String handle;

  /// The package it opens with (from a budget row or a Today card).
  final String? packageId;

  @override
  ConsumerState<CreatorProfileScreen> createState() =>
      _CreatorProfileScreenState();
}

class _CreatorProfileScreenState extends ConsumerState<CreatorProfileScreen> {
  late String? _picked = widget.packageId;

  /// "Ready sooner" belongs to the package it was asked for.
  String? _rushFor;
  final Set<String> _reported = <String>{};

  /// Reported from here: gone at once, and the next answer leaves it out.
  bool _introGone = false;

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

  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(creatorPageProvider(widget.handle));
    final page = answer.valueOrNull;
    if (page == null) {
      return HirePage(
        title: '@${widget.handle}',
        children: <Widget>[
          if (answer.hasError)
            MvError(
              answer.error!,
              onRetry: () => ref.invalidate(creatorPageProvider(widget.handle)),
            )
          else
            const Center(child: EcomsLogoLoader(size: 72)),
        ],
      );
    }
    final channel = jsonMap(page['profile'] ?? page['channel']);
    // QA-11: a test creator has no public page; only the API's own word says so.
    final open = page['public_page'] != false;
    final creator = CreatorModel.fromPage(page);
    final lists = ref.watch(shortlistsProvider).valueOrNull;
    final subject = Subject(
      creator,
      saved:
          lists?.any((list) => list.handles.contains(creator.handle)) ?? false,
    );
    final packages = packagesOf(channel);
    final pack =
        packages.where((p) => p.id == _picked).firstOrNull ??
        packages
            .where((p) => PackagePrice.of(p.terms).basis == PriceBasis.total)
            .firstOrNull ??
        packages.firstOrNull;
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
    final results = _results(context, page, channel);
    final profile = ref.watch(authControllerProvider).profile;
    // D4: "Hire" only where both sides may; everywhere else the same panel invites.
    final hiring =
        creator.hireOpen &&
        featureOpen(profile, 'direct_hire') &&
        (profile?.can('hire.manage') ?? false);
    final gate = inviteGate(ref);
    final priced = pack == null
        ? null
        : _priceOf(ref, creator.handle, pack, hiring: hiring);
    final path =
        '/network/creators/${Uri.encodeComponent(widget.handle)}/reviews';

    return ProfileFrame(
      key: const ValueKey<String>('creator-profile'),
      title: '@${widget.handle}',
      actions: <Widget>[
        if (open)
          MvIconButton(
            key: const ValueKey<String>('profile-share'),
            icon: Icons.ios_share_rounded,
            label: context.mv('mv.p.share'),
            onPressed: () => unawaited(_share()),
          ),
        SaveMark(subject, onPhoto: false),
      ],
      head: _head(context, page, channel, creator, today),
      sections: <MvSection>[
        if (intro is Json && intro['url'] is String)
          MvSection(
            'meet',
            context.mv('mv.intro.nav'),
            _Meet(
              creator: creator,
              seconds: (intro['seconds'] as num?)?.toInt(),
              onReported: () => setState(() => _introGone = true),
            ),
          ),
        if (stats.isNotEmpty)
          MvSection('channels', context.mv('mv.p.channels'), _Channels(stats)),
        if (pack != null)
          MvSection(
            'rates',
            context.mv('mv.p.rates'),
            MvColumn(
              children: <Widget>[
                _RateList(
                  packages: packages,
                  picked: pack.id,
                  onPick: (id) => setState(() => _picked = id),
                ),
                _HirePanel(
                  subject: subject,
                  pack: pack,
                  priced: priced!,
                  hiring: hiring,
                  canMessage: gate == Gate.open,
                  onRush: (on) =>
                      setState(() => _rushFor = on ? pack.id : null),
                ),
              ],
            ),
          )
        else
          MvSection(
            'rates',
            context.mv('mv.p.rates'),
            _AskPanel(subject: subject, canMessage: gate == Gate.open),
          ),
        if (videos.isNotEmpty)
          MvSection(
            'videos',
            context.mv('mv.p.videos'),
            _Videos(
              videos: videos,
              total: (channel['video_count'] as num?)?.toInt() ?? videos.length,
              handle: widget.handle,
              open: open,
            ),
          ),
        MvSection(
          'reviews',
          context.mv('mv.p.reviews'),
          MvWhenNear(
            child: ReviewBlock(
              path: path,
              title: context.mv('mv.p.sellerReviews'),
            ),
          ),
        ),
        if (results.isNotEmpty)
          MvSection(
            'results',
            context.mv('mv.p.results'),
            MvPanel(
              children: <Widget>[
                MvHead(context.mv('mv.p.resultsTitle')),
                MvFacts(results),
              ],
            ),
          ),
        MvSection(
          'about',
          context.mv('mv.p.about'),
          _About(
            about: jsonMap(channel['about']),
            handle: widget.handle,
            open: open,
          ),
        ),
      ],
      tail: <Widget>[MvWhenNear(child: _AlsoLookAt(widget.handle))],
      bar: pack == null
          ? null
          : _bar(context, subject, pack, priced!, hiring: hiring, gate: gate),
    );
  }

  _Priced _priceOf(
    WidgetRef ref,
    String handle,
    RatePackage pack, {
    required bool hiring,
  }) {
    final rush = _rushFor == pack.id;
    final price = PackagePrice.of(pack.terms);
    final amount = price.fundingPaisa + (rush ? pack.rushPaisa : 0);
    final AsyncValue<FeeQuote>? answer = hiring
        ? ref.watch(
            hireQuoteProvider((handle: handle, packageId: pack.id, rush: rush)),
          )
        : amount > 0
        ? ref.watch(dealQuoteProvider(amount))
        : null;
    var quote = answer?.valueOrNull;
    // The answer for another amount is not this package's price.
    if (!hiring && quote?.creatorPaisa != amount) quote = null;
    return _Priced(
      price: price,
      rush: rush,
      quote: quote,
      error: quote == null ? answer?.error : null,
    );
  }

  Widget _bar(
    BuildContext context,
    Subject subject,
    RatePackage pack,
    _Priced priced, {
    required bool hiring,
    required Gate gate,
  }) {
    final name = <String, Object?>{'name': subject.creator.firstName};
    final nothingNow = priced.price.basis == PriceBasis.delivery;
    return PriceBar(
      name: pack.title ?? context.format(pack.format),
      price: priced.quote != null
          ? context.taka(priced.quote!.totalPaisa)
          : nothingNow
          ? context.mv('mv.p.commission')
          : null,
      lead: gate == Gate.open
          ? MvIconButton(
              key: const ValueKey<String>('bar-message'),
              icon: Icons.chat_bubble_outline_rounded,
              label: context.mv('mv.message'),
              filled: true,
              onPressed: () => unawaited(
                openCreatorChat(
                  context,
                  ref,
                  handle: subject.handle,
                  name: subject.creator.firstName,
                ),
              ),
            )
          : null,
      button: hiring
          ? MvButton.main(
              context.mv(nothingNow ? 'mv.p.start' : 'mv.p.hireMost', name),
              onPressed: () => unawaited(
                openHirePage(subject.handle, pack.id, rush: priced.rush),
              ),
            )
          : InviteButton(subject, name: 'bar-invite'),
    );
  }

  List<Widget> _head(
    BuildContext context,
    Json page,
    Json channel,
    CreatorModel creator,
    TodayCard? today,
  ) {
    final availability = _availability(context, channel['availability']);
    final bio = context.bangla
        ? (page['bio_bn'] ?? page['bio_en']) as String?
        : (page['bio_en'] ?? page['bio_bn']) as String?;
    final facts = <(String, String)>[
      if (creator.rating != null && creator.reviews > 0)
        (
          '★ ${context.digits(creator.rating)}',
          context.mv('mv.p.fact.reviews', <String, Object?>{
            'n': creator.reviews,
          }),
        ),
      ..._results(context, page, channel),
    ];
    return <Widget>[
      ClipRRect(
        borderRadius: const BorderRadius.all(Radius.circular(18)),
        child: SizedBox(
          height: 320,
          child: Stack(
            fit: StackFit.expand,
            children: <Widget>[
              MvPhoto(
                name: creator.name,
                url: creator.photo,
                niche: creator.niches.firstOrNull,
                letter: 110,
              ),
              if (today != null)
                Positioned(
                  left: 12,
                  right: 12,
                  bottom: 12,
                  child: _TodayChip(
                    card: today,
                    creator: creator,
                    onTap: () => unawaited(_watch(today)),
                  ),
                ),
            ],
          ),
        ),
      ),
      if (availability != null)
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: MvPill(availability.text, good: availability.open),
        ),
      Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Semantics(
            header: true,
            child: MvName(
              creator.name,
              verified: creator.verified,
              style: EcomsbdType.pageTitle.copyWith(color: EcomsbdColors.ink),
              maxLines: 3,
            ),
          ),
          const SizedBox(height: 3),
          Text(
            <String>[
              '@${creator.handle}',
              context.mv('mv.p.level', <String, Object?>{'n': creator.level}),
              if (creator.districts.isNotEmpty)
                context.mv('mv.audience', <String, Object?>{
                  'place': creator.districts.first,
                }),
            ].join(' · '),
            style: mvSoft,
          ),
        ],
      ),
      if (bio != null && bio.trim().isNotEmpty) Text(bio, style: mvBody),
      MvTags(
        plain: <String>[
          for (final niche in creator.niches) context.niche(niche),
        ],
        good: <String>[
          for (final badge in jsonStrings(channel['badges']))
            if (_badges.contains(badge)) context.mv('mv.w.$badge'),
        ],
      ),
      if (facts.isNotEmpty) MvFacts(facts),
    ];
  }
}

({String text, bool open})? _availability(BuildContext context, Object? value) {
  if (value is! Json) return null;
  if (value['status'] == 'CLOSED') {
    return (text: context.mv('mv.w.closed'), open: false);
  }
  final until = DateTime.tryParse('${value['until']}');
  if (value['status'] == 'BUSY' &&
      until != null &&
      until.isAfter(DateTime.now())) {
    return (
      text: context.mv('mv.w.busy', <String, Object?>{
        'date': shortDay(context, until),
      }),
      open: false,
    );
  }
  return (text: context.mv('mv.w.open'), open: true);
}

/// "5 Dec" in Dhaka, in the reader's language.
String shortDay(BuildContext context, DateTime at) {
  final day = inDhaka(at);
  return context.digits(
    MaterialLocalizations.of(
      context,
    ).formatShortMonthDay(DateTime(day.year, day.month, day.day)),
  );
}

/// What their work brought, from finished work only and in bands (D2).
List<(String, String)> _results(BuildContext context, Json page, Json channel) {
  final record = jsonMap(channel['hire_record']);
  final onTime = (record['on_time_bps'] as num?)?.toInt();
  return <(String, String)>[
    if (page['delivered_band'] case final String band)
      (context.digits(band), context.mv('mv.p.fact.orders')),
    if (record['finished_band'] case final String band)
      (context.digits(band), context.mv('mv.p.fact.jobs')),
    if (onTime != null)
      (context.percent(onTime), context.mv('mv.p.fact.onTime')),
  ];
}

/// The web's direct-hire form: the brief, the dates and the payment live there.
Future<void> openHirePage(
  String handle,
  String packageId, {
  bool rush = false,
}) => openLink(
  Uri.https(Env.webDashboardHost, '/creators/hire', <String, String>{
    'handle': handle,
    'package': packageId,
    if (rush) 'rush': '1',
  }).toString(),
);

class _TodayChip extends StatelessWidget {
  const _TodayChip({
    required this.card,
    required this.creator,
    required this.onTap,
  });

  final TodayCard card;
  final CreatorModel creator;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Material(
    color: const Color(0xF5FFFFFF),
    borderRadius: const BorderRadius.all(Radius.circular(14)),
    clipBehavior: Clip.antiAlias,
    child: InkWell(
      key: const ValueKey<String>('profile-today'),
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.all(10),
        child: Row(
          children: <Widget>[
            MvFace(
              name: creator.name,
              url: card.imageUrl ?? creator.photo,
              niche: creator.niches.firstOrNull,
              size: 40,
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    cardWords(card, context.mv, bangla: context.bangla).line,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: mvStrong,
                  ),
                  Text(
                    context.mv('mv.p.seeToday', <String, Object?>{
                      'name': creator.firstName,
                    }),
                    style: mvSoft,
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

/// The creator's intro video: it plays on a tap, never by itself.
class _Meet extends ConsumerStatefulWidget {
  const _Meet({
    required this.creator,
    required this.seconds,
    required this.onReported,
  });

  final CreatorModel creator;
  final int? seconds;
  final VoidCallback onReported;

  @override
  ConsumerState<_Meet> createState() => _MeetState();
}

class _MeetState extends ConsumerState<_Meet> {
  bool _asking = false;
  bool _busy = false;
  Object? _error;

  Future<void> _report(String reason) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref
          .read(marketV2RepositoryProvider)
          .reportIntro(widget.creator.handle, reason);
      if (!mounted) return;
      mvToast(context, context.mv('mv.intro.report.done'));
      widget.onReported();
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
    final creator = widget.creator;
    final title = context.mv('mv.intro.meet', <String, Object?>{
      'name': creator.name,
    });
    return MvPanel(
      key: const ValueKey<String>('creator-intro'),
      children: <Widget>[
        MvHead(
          title,
          sub: widget.seconds == null
              ? null
              : context.mv('mv.intro.length', <String, Object?>{
                  'n': widget.seconds,
                }),
        ),
        ClipRRect(
          borderRadius: const BorderRadius.all(Radius.circular(14)),
          child: ColoredBox(
            color: EcomsbdColors.cell,
            child: VideoPoster(
              key: const ValueKey<String>('intro-video'),
              poster: creator.photo,
              title: title,
              load: () async => switch ((await ref
                  .read(marketV2RepositoryProvider)
                  .creatorPage(creator.handle))['intro']) {
                {'url': final String url} => url,
                _ => null,
              },
            ),
          ),
        ),
        if (_error case final Object error) MvError(error),
        if (_asking) ...<Widget>[
          Text(context.mv('mv.intro.report.title'), style: mvStrong),
          for (final reason in reportReasons)
            MvButton(
              context.mv('mv.report.$reason'),
              key: ValueKey<String>('intro-report-$reason'),
              onPressed: _busy ? null : () => unawaited(_report(reason)),
            ),
          MvLink(
            context.mv('mv.cancel'),
            onPressed: _busy ? null : () => setState(() => _asking = false),
          ),
        ] else
          MvLink(
            context.mv('mv.intro.report'),
            key: const ValueKey<String>('intro-report'),
            onPressed: () => setState(() => _asking = true),
          ),
      ],
    );
  }
}

/// One card per channel, each saying who checked its numbers (D2).
class _Channels extends StatelessWidget {
  const _Channels(this.stats);

  final List<ChannelStat> stats;

  @override
  Widget build(BuildContext context) {
    final followers = stats.fold<int>(0, (sum, s) => sum + (s.followers ?? 0));
    return MvColumn(
      children: <Widget>[
        MvHead(
          context.mv('mv.p.channels'),
          sub: followers > 0 && stats.length > 1
              ? context.mv('mv.p.across', <String, Object?>{
                  'n': context.short(followers),
                  'c': stats.length,
                })
              : null,
        ),
        MvSideCards(
          children: <Widget>[for (final stat in stats) _channel(context, stat)],
        ),
      ],
    );
  }

  Widget _channel(BuildContext context, ChannelStat stat) {
    final label = platformLabel(stat.platform);
    final name = label.isEmpty ? stat.platform : label;
    final source = sourceKey(stat);
    final told = source == 'mv.p.src.told';
    final url = stat.url;
    final readAt = DateTime.tryParse('${stat.readAt}');
    return MvPanel(
      gap: 10,
      children: <Widget>[
        Row(
          children: <Widget>[
            PlatformMark(stat.platform, size: 36),
            const SizedBox(width: 10),
            Expanded(child: Text(name, style: mvStrong)),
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
        if (stat.followers != null)
          Text.rich(
            TextSpan(
              children: <InlineSpan>[
                TextSpan(
                  text: context.short(stat.followers!),
                  style: EcomsbdType.pageTitle,
                ),
                TextSpan(text: ' ${context.mv('mv.followersWord')}'),
              ],
            ),
            style: mvSoft,
          ),
        if (stat.medianViews != null || stat.engagementBps != null)
          MvEqualRow(
            children: <Widget>[
              if (stat.medianViews != null)
                MvBox(
                  value: context.short(stat.medianViews!),
                  label: context.mv('mv.viewsWord'),
                ),
              if (stat.engagementBps != null)
                MvBox(
                  value: context.percent(stat.engagementBps!),
                  label: context.mv('mv.engWord'),
                ),
            ],
          ),
        Text(
          context.mv(source, <String, Object?>{
            'date': readAt == null ? '' : shortDay(context, readAt),
          }),
          style: mvStrong.copyWith(
            fontSize: 13,
            color: told ? EcomsbdColors.soft : EcomsbdColors.goodInk,
          ),
        ),
      ],
    );
  }
}

/// The packages; picking one fills the price panel.
class _RateList extends StatelessWidget {
  const _RateList({
    required this.packages,
    required this.picked,
    required this.onPick,
  });

  final List<RatePackage> packages;
  final String picked;
  final ValueChanged<String> onPick;

  /// "Facebook · 5 days · 2 changes · plus commission".
  String _line(BuildContext context, RatePackage pack, PackagePrice price) {
    final cap = price.capPaisa ?? 0;
    final base = (pack.terms['base_paisa'] as num?)?.toInt() ?? 0;
    Map<String, Object?> money(int paisa) => <String, Object?>{
      'price': context.taka(paisa),
    };
    return <String>[
      platformLabel(pack.platform),
      if (price.basis == PriceBasis.delivery) context.mv('mv.p.onDelivery'),
      if (price.basis == PriceBasis.views && cap > 0)
        context.mv('mv.p.upTo', money(cap)),
      if (price.basis == PriceBasis.clicks && cap > 0)
        context.mv('mv.p.upToClicks', money(cap)),
      if (base > 0) context.mv('mv.p.plusBase', money(base)),
      context.mv('mv.days', <String, Object?>{'n': pack.deliveryDays}),
      if (pack.revisions > 0)
        context.mv('mv.changes', <String, Object?>{'n': pack.revisions}),
      if (price.plusCommission && price.basis != PriceBasis.delivery)
        context.mv('mv.p.plusCommission'),
    ].where((part) => part.isNotEmpty).join(' · ');
  }

  @override
  Widget build(BuildContext context) {
    final side = MvSideScope.of(context);
    return MvPanel(
      key: const ValueKey<String>('creator-rates'),
      gap: 10,
      children: <Widget>[
        MvHead(context.mv('mv.p.rates'), sub: context.mv('mv.p.pick')),
        for (final pack in packages)
          Builder(
            builder: (context) {
              final price = PackagePrice.of(pack.terms);
              final on = pack.id == picked;
              final unit = switch (price.basis) {
                PriceBasis.total => null,
                PriceBasis.views => 'mv.p.per1000',
                PriceBasis.clicks => 'mv.p.perClick',
                PriceBasis.delivery => 'mv.p.perDelivery',
              };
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
                    key: ValueKey<String>('rate-${pack.id}'),
                    onTap: () => onPick(pack.id),
                    child: Padding(
                      padding: const EdgeInsets.all(12),
                      child: Row(
                        children: <Widget>[
                          Icon(
                            price.basis == PriceBasis.delivery
                                ? formatIcon(commissionOnly)
                                : price.basis == PriceBasis.total
                                ? formatIcon(pack.format)
                                : Icons.visibility_outlined,
                            size: 24,
                          ),
                          const SizedBox(width: 11),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: <Widget>[
                                Text(
                                  pack.title ?? context.format(pack.format),
                                  style: mvStrong,
                                ),
                                Text(
                                  _line(context, pack, price),
                                  style: mvSoft.copyWith(fontSize: 13),
                                ),
                              ],
                            ),
                          ),
                          const SizedBox(width: 8),
                          ConstrainedBox(
                            constraints: const BoxConstraints(maxWidth: 120),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.end,
                              children: <Widget>[
                                Text(
                                  price.paisa == null
                                      ? context.mv('mv.p.commission')
                                      : context.taka(price.paisa!),
                                  textAlign: TextAlign.end,
                                  style: mvPrice.copyWith(fontSize: 16),
                                ),
                                if (unit != null)
                                  Text(
                                    context.mv(unit),
                                    textAlign: TextAlign.end,
                                    style: mvSoft.copyWith(fontSize: 12),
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
            },
          ),
      ],
    );
  }
}

/// What the picked package costs this shop, always from the API (D5).
class _Priced {
  const _Priced({
    required this.price,
    required this.rush,
    this.quote,
    this.error,
  });

  final PackagePrice price;
  final bool rush;
  final FeeQuote? quote;
  final Object? error;
}

class _HirePanel extends ConsumerWidget {
  const _HirePanel({
    required this.subject,
    required this.pack,
    required this.priced,
    required this.hiring,
    required this.canMessage,
    required this.onRush,
  });

  final Subject subject;
  final RatePackage pack;
  final _Priced priced;
  final bool hiring;
  final bool canMessage;
  final ValueChanged<bool> onRush;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final creator = subject.creator;
    final name = creator.firstName;
    final price = priced.price;
    final quote = priced.quote;
    final total = price.basis == PriceBasis.total;
    final nothingNow = price.basis == PriceBasis.delivery;
    final rushDays = total ? pack.rushDays : null;
    final range = total
        ? ref
              .watch(
                priceRangeProvider((
                  format: pack.format,
                  platform: pack.platform,
                  handle: pack.platform == null ? null : creator.handle,
                  niche: pack.platform == null
                      ? creator.niches.firstOrNull
                      : null,
                )),
              )
              .valueOrNull
        : null;
    final fair = price.paisa == null ? null : fairMark(price.paisa!, range);
    final refused = ref.watch(creatorActionsProvider).problems[creator.handle];
    final problem = quote?.problem == null
        ? null
        : context.maybe('hire.w.problem.${quote!.problem}');
    final protection = quote?.protection == null
        ? null
        : context.maybe('hire.w.protection.${quote!.protection}');
    final offer = context.bangla ? quote?.offerBn : quote?.offerEn;
    return MvPanel(
      key: const ValueKey<String>('hire-panel'),
      children: <Widget>[
        MvHead(
          pack.title ?? context.format(pack.format),
          trailing: Text(
            context.mv('mv.days', <String, Object?>{
              'n': priced.rush && rushDays != null
                  ? rushDays
                  : pack.deliveryDays,
            }),
            style: mvSoft,
          ),
        ),
        if (nothingNow)
          Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(context.mv('mv.p.freeStart'), style: mvStrong),
              const SizedBox(height: 3),
              Text(context.mv('mv.p.freeStartBody'), style: mvSoft),
            ],
          )
        else ...<Widget>[
          _SumLine(
            context.mv(total ? 'mv.p.gets' : 'mv.p.getsMost', <String, Object?>{
              'name': name,
            }),
            context.taka(price.fundingPaisa),
          ),
          if (rushDays != null)
            Row(
              children: <Widget>[
                Switch(
                  key: const ValueKey<String>('rush'),
                  value: priced.rush,
                  onChanged: onRush,
                ),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    context.mv('mv.p.rush', <String, Object?>{'n': rushDays}),
                    style: mvBody,
                  ),
                ),
                Text('+${context.taka(pack.rushPaisa)}', style: mvStrong),
              ],
            ),
          if (quote != null) ...<Widget>[
            _SumLine(
              context.mv('mv.p.fee', <String, Object?>{
                'pct': context.percent(quote.feeBps),
              }),
              context.taka(quote.feeGrossPaisa),
            ),
            if (quote.discountPaisa > 0)
              _SumLine(
                offer ?? context.mv('mv.p.offer'),
                '−${context.taka(quote.discountPaisa)}',
                color: EcomsbdColors.goodInk,
              ),
            const Divider(height: 1, color: EcomsbdColors.line),
            _SumLine(
              context.mv(total ? 'mv.p.total' : 'mv.p.totalMost'),
              context.taka(quote.totalPaisa),
              big: true,
            ),
          ] else if (priced.error == null)
            const MvWait(height: 52),
          if (fair != null && range != null) _FairBar(fair: fair, range: range),
        ],
        if (priced.error != null) MvError(priced.error!),
        if (problem != null) MvNote(problem, bad: true),
        if (refused != null) MvError(refused),
        if (hiring) ...<Widget>[
          MvButton.main(
            nothingNow
                ? context.mv('mv.p.start', <String, Object?>{'name': name})
                : total && quote != null
                ? context.mv('mv.p.hire', <String, Object?>{
                    'name': name,
                    'price': context.taka(quote.totalPaisa),
                  })
                : context.mv('mv.p.hireMost', <String, Object?>{'name': name}),
            key: const ValueKey<String>('profile-hire'),
            onPressed: () => unawaited(
              openHirePage(creator.handle, pack.id, rush: priced.rush),
            ),
          ),
        ],
        MvButtonRow(
          children: <Widget>[
            if (canMessage) _MessageButton(creator),
            InviteButton(subject, name: 'profile-invite', quiet: hiring),
          ],
        ),
        if (hiring && protection != null)
          quote!.protection == 'DIRECT_UNPROTECTED'
              ? MvNote(protection)
              : Text(protection, style: mvSoft),
        if (hiring && paymentStepsOpen) _Steps(name),
      ],
    );
  }
}

/// A creator without a rate card yet: nothing to price, still somebody to invite or write to.
class _AskPanel extends ConsumerWidget {
  const _AskPanel({required this.subject, required this.canMessage});

  final Subject subject;
  final bool canMessage;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final refused = ref.watch(creatorActionsProvider).problems[subject.handle];
    return MvPanel(
      key: const ValueKey<String>('hire-panel'),
      children: <Widget>[
        Text(context.mv('mv.p.noRates'), style: mvBody),
        if (refused != null) MvError(refused),
        MvButtonRow(
          children: <Widget>[
            if (canMessage) _MessageButton(subject.creator),
            InviteButton(subject, name: 'profile-invite'),
          ],
        ),
      ],
    );
  }
}

class _MessageButton extends ConsumerWidget {
  const _MessageButton(this.creator);

  final CreatorModel creator;

  @override
  Widget build(BuildContext context, WidgetRef ref) => MvButton(
    context.mv('mv.message'),
    key: const ValueKey<String>('profile-message'),
    onPressed: () => unawaited(
      openCreatorChat(
        context,
        ref,
        handle: creator.handle,
        name: creator.firstName,
      ),
    ),
  );
}

class _SumLine extends StatelessWidget {
  const _SumLine(this.label, this.value, {this.big = false, this.color});

  final String label;
  final String value;
  final bool big;
  final Color? color;

  @override
  Widget build(BuildContext context) => Row(
    children: <Widget>[
      Expanded(
        child: Text(
          label,
          style: (big ? mvStrong : mvBody).copyWith(color: color),
        ),
      ),
      const SizedBox(width: 10),
      Text(
        value,
        style: big
            ? mvPrice.copyWith(fontSize: 22)
            : mvStrong.copyWith(color: color),
      ),
    ],
  );
}

/// Where the price sits between the usual prices of the same work.
class _FairBar extends StatelessWidget {
  const _FairBar({required this.fair, required this.range});

  final ({int at, String word}) fair;
  final PriceRange range;

  @override
  Widget build(BuildContext context) => Container(
    key: const ValueKey<String>('fair-price'),
    padding: const EdgeInsets.all(12),
    decoration: const BoxDecoration(
      color: EcomsbdColors.cell,
      borderRadius: BorderRadius.all(Radius.circular(12)),
    ),
    child: MvColumn(
      gap: 8,
      children: <Widget>[
        Text(context.mv(fair.word), style: mvStrong),
        ExcludeSemantics(
          child: SizedBox(
            height: 16,
            child: Stack(
              alignment: Alignment.center,
              children: <Widget>[
                const DecoratedBox(
                  decoration: BoxDecoration(
                    color: Color(0xFFCFE6D8),
                    borderRadius: EcomsbdRadii.round,
                  ),
                  child: SizedBox(height: 8, width: double.infinity),
                ),
                Align(
                  alignment: Alignment(fair.at / 50 - 1, 0),
                  child: const DecoratedBox(
                    decoration: ShapeDecoration(
                      color: EcomsbdColors.ink,
                      shape: CircleBorder(
                        side: BorderSide(color: Colors.white, width: 3),
                      ),
                    ),
                    child: SizedBox.square(dimension: 16),
                  ),
                ),
              ],
            ),
          ),
        ),
        Row(
          children: <Widget>[
            Text(context.taka(range.lowPaisa!), style: mvSoft),
            Expanded(
              child: Text(
                context.mv('mv.p.usual'),
                textAlign: TextAlign.center,
                style: mvSoft,
              ),
            ),
            Text(context.taka(range.highPaisa!), style: mvSoft),
          ],
        ),
      ],
    ),
  );
}

class _Steps extends StatelessWidget {
  const _Steps(this.name);

  final String name;

  @override
  Widget build(BuildContext context) {
    final who = <String, Object?>{'name': name};
    return MvColumn(
      gap: 8,
      children: <Widget>[
        Text(context.mv('mv.p.steps'), style: mvStrong),
        MvReasons(<String>[
          context.mv('mv.p.step1', who),
          context.mv('mv.p.step2'),
          context.mv('mv.p.step3', who),
        ]),
      ],
    );
  }
}

class _Videos extends StatelessWidget {
  const _Videos({
    required this.videos,
    required this.total,
    required this.handle,
    required this.open,
  });

  final List<Json> videos;
  final int total;
  final String handle;

  /// The creator has a public page, where all the videos are.
  final bool open;

  @override
  Widget build(BuildContext context) => MvColumn(
    children: <Widget>[
      MvHead(
        context.mv('mv.p.videos'),
        trailing: open && total > videos.length
            ? MvLink(
                context.mv('mv.p.allVideos', <String, Object?>{'n': total}),
                onPressed: () => unawaited(
                  openLink('https://ecomsbd.com/@$handle?tab=videos'),
                ),
              )
            : null,
      ),
      for (var i = 0; i < videos.length; i += 2)
        MvEqualRow(
          gap: 10,
          children: <Widget>[
            for (final video in videos.skip(i).take(2)) _video(context, video),
            if (i + 1 == videos.length) const SizedBox.shrink(),
          ],
        ),
    ],
  );

  Widget _video(BuildContext context, Json video) {
    final platform = video['platform'] as String?;
    final views = (video['views'] as num?)?.toInt();
    final title = video['title'] as String?;
    final words = title == null || title.isEmpty
        ? platformLabel(platform)
        : title;
    return Material(
      color: EcomsbdColors.navyMid,
      borderRadius: const BorderRadius.all(Radius.circular(14)),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: () => unawaited(openLink('${video['url']}')),
        child: Padding(
          padding: const EdgeInsets.all(11),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Row(
                children: <Widget>[
                  PlatformMark(platform, size: 26),
                  const SizedBox(width: 7),
                  if (views != null)
                    Expanded(
                      child: Text(
                        context.short(views),
                        style: mvStrong.copyWith(color: Colors.white),
                      ),
                    ),
                ],
              ),
              const SizedBox(height: 22),
              const Center(
                child: Icon(
                  Icons.play_circle_fill_rounded,
                  size: 42,
                  color: Colors.white,
                ),
              ),
              const SizedBox(height: 22),
              if (video['sponsored'] == true) ...<Widget>[
                MvPill(context.mv('mv.p.paidWork')),
                const SizedBox(height: 6),
              ],
              Text(
                words,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: mvStrong.copyWith(fontSize: 13.5, color: Colors.white),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _About extends StatelessWidget {
  const _About({required this.about, required this.handle, required this.open});

  final Json about;
  final String handle;
  final bool open;

  @override
  Widget build(BuildContext context) {
    final rows = <(String, String)>[
      for (final (label, field) in const <(String, String)>[
        ('mv.p.languages', 'languages'),
        ('mv.p.style', 'style_tags'),
        ('mv.p.audience', 'districts'),
        ('mv.p.brands', 'brands'),
      ])
        if (jsonStrings(about[field]) case final List<String> values
            when values.isNotEmpty)
          (context.mv(label), values.join(', ')),
    ];
    return MvPanel(
      children: <Widget>[
        MvHead(context.mv('mv.p.about')),
        if (rows.isNotEmpty) MvAboutRows(rows),
        MvNote(context.mv('mv.p.contact')),
        if (open)
          MvLink(
            context.mv('mv.p.public'),
            onPressed: () =>
                unawaited(openLink('https://ecomsbd.com/@$handle')),
          )
        else
          MvNote(
            context.mv('mv.p.private'),
            key: const ValueKey<String>('private-profile'),
          ),
      ],
    );
  }
}

/// "People also look at": creators close in niche, size and price.
class _AlsoLookAt extends ConsumerWidget {
  const _AlsoLookAt(this.handle);

  final String handle;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final items =
        ref
            .watch(similarCreatorsProvider(handle))
            .valueOrNull
            ?.take(6)
            .toList() ??
        const <CreatorModel>[];
    if (items.isEmpty) return const SizedBox.shrink();
    return MvColumn(
      key: const ValueKey<String>('also-look-at'),
      children: <Widget>[
        MvHead(context.mv('mv.p.also')),
        MvRail(
          children: <Widget>[
            for (final creator in items)
              SizedBox(
                width: 236,
                child: CreatorRow(
                  creator,
                  onTap: opens(
                    context,
                    () => CreatorProfileScreen(handle: creator.handle),
                  ),
                ),
              ),
          ],
        ),
      ],
    );
  }
}

/// A creator on one line: photo, name, niche and the price.
class CreatorRow extends StatelessWidget {
  const CreatorRow(this.creator, {required this.onTap, super.key});

  final CreatorModel creator;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final price = shownPrice(creator);
    final where = context.whereabouts(creator);
    return Material(
      color: Colors.white,
      shape: const RoundedRectangleBorder(
        borderRadius: EcomsbdRadii.row,
        side: BorderSide(color: Color(0x1410192D)),
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Row(
            children: <Widget>[
              MvThumb(
                name: creator.name,
                url: creator.photo,
                niche: creator.niches.firstOrNull,
              ),
              const SizedBox(width: 11),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      creator.name,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: mvStrong,
                    ),
                    if (where.isNotEmpty)
                      Text(
                        where,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: mvSoft.copyWith(fontSize: 12.5),
                      ),
                    if (price?.paisa case final int paisa)
                      Text(
                        '${price!.format == null ? context.mv('mv.from') : context.format(price.format!)} ${context.taka(paisa)}',
                        style: mvStrong.copyWith(fontSize: 13.5),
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
