import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/market/market_v2.dart';
import '../../data/market/market_v2_api.dart';
import '../../data/seller/creators.dart' show creatorTotalsProvider;
import '../../design/tokens.dart';
import '../seller/seller_go.dart' show openCreator;
import 'mv_ui.dart';
import 'profile_parts.dart';
import 'today.dart';

/// The parts of a creator's page: today's card, the intro video, the channels, the videos,
/// about them and who is like them. A part without data is not drawn (D1); contact details
/// are never shown.

({String text, bool open})? creatorAvailability(
  BuildContext context,
  Object? value,
) {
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

class CreatorTodayChip extends StatelessWidget {
  const CreatorTodayChip({
    required this.card,
    required this.creator,
    required this.onTap,
    super.key,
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

/// The creator's intro video: a tap opens it in YouTube.
class MeetCreator extends ConsumerStatefulWidget {
  const MeetCreator({
    required this.creator,
    required this.youtubeId,
    required this.onReported,
    super.key,
  });

  final CreatorModel creator;
  final String youtubeId;
  final VoidCallback onReported;

  @override
  ConsumerState<MeetCreator> createState() => _MeetCreatorState();
}

class _MeetCreatorState extends ConsumerState<MeetCreator> {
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
    return MvPanel(
      key: const ValueKey<String>('creator-intro'),
      children: <Widget>[
        MvHead(
          context.mv('mv.intro.meet', <String, Object?>{'name': creator.name}),
        ),
        IntroPoster(youtubeId: widget.youtubeId, photo: creator.photo),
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

class CreatorVideos extends StatelessWidget {
  const CreatorVideos({
    required this.videos,
    required this.total,
    required this.handle,
    required this.open,
    super.key,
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

class CreatorAbout extends StatelessWidget {
  const CreatorAbout({
    required this.about,
    required this.handle,
    required this.open,
    super.key,
  });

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
class AlsoLookAt extends ConsumerWidget {
  const AlsoLookAt(this.handle, {this.priced = true, super.key});

  final String handle;

  /// Paid jobs are open: their prices may be named (D9).
  final bool priced;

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
    final total = wholePrices(ref, priced ? items : const <CreatorModel>[]);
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
                  total: total(creator),
                  onTap: () => openCreator(context, creator.handle),
                ),
              ),
          ],
        ),
      ],
    );
  }
}

/// What each one's shown price costs this shop in all, as on every card: the API puts the fee
/// on. `null` while it is on its way.
int? Function(CreatorModel creator) wholePrices(
  WidgetRef ref,
  List<CreatorModel> creators,
) {
  final asked = <int>{
    for (final creator in creators)
      if (shownPrice(creator)?.paisa case final int paisa when paisa > 0) paisa,
  };
  final totals = ref
      .watch(creatorTotalsProvider(asked.take(60).join(',')))
      .valueOrNull;
  return (creator) => totals?[shownPrice(creator)?.paisa];
}

/// A creator on one line: photo, name, niche and the price.
class CreatorRow extends StatelessWidget {
  const CreatorRow(this.creator, {required this.onTap, this.total, super.key});

  final CreatorModel creator;

  /// What the shop pays in all, the fee in it; without it no price is shown.
  final int? total;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final price = total == null ? null : shownPrice(creator);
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
                    if (price != null)
                      Text(
                        '${price.format == null ? context.mv('mv.from') : context.format(price.format!)} ${context.taka(total!)}',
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
