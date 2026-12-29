import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../data/market/trust.dart';
import '../../design/components/pills.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../market_deals/deal_video.dart';
import 'mv_ui.dart';

/// One part of a profile, with its name in the menu.
class MvSection {
  const MvSection(this.id, this.label, this.child);

  final String id;
  final String label;
  final Widget child;
}

/// A creator's or a shop's page: a bar with the way back, the head, a menu of the parts that
/// stays in sight, the parts, and the price at the bottom.
class ProfileFrame extends StatefulWidget {
  const ProfileFrame({
    required this.title,
    required this.head,
    required this.sections,
    this.tail = const <Widget>[],
    this.actions = const <Widget>[],
    this.bar,
    super.key,
  });

  /// In the top bar: "@handle" or the shop's name.
  final String title;
  final List<Widget> head;
  final List<MvSection> sections;
  final List<Widget> tail;
  final List<Widget> actions;
  final Widget? bar;

  @override
  State<ProfileFrame> createState() => _ProfileFrameState();
}

class _ProfileFrameState extends State<ProfileFrame> {
  final ScrollController _scroll = ScrollController();
  final Map<String, GlobalKey> _keys = <String, GlobalKey>{};
  String? _at;
  bool _measuring = false;

  GlobalKey _keyOf(String id) => _keys.putIfAbsent(id, GlobalKey.new);

  @override
  void initState() {
    super.initState();
    _scroll.addListener(_track);
  }

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  /// The part being read is dark in the menu. Measured after the frame: while the page is
  /// told that it scrolls, the parts are still where they were.
  void _track() {
    if (_measuring) return;
    _measuring = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _measuring = false;
      if (mounted) _measure();
    });
  }

  void _measure() {
    final limit = MediaQuery.sizeOf(context).height * 0.4;
    String? at;
    for (final section in widget.sections) {
      final box = _keyOf(section.id).currentContext?.findRenderObject();
      if (box is! RenderBox || !box.attached) continue;
      if (box.localToGlobal(Offset.zero).dy < limit) at = section.id;
    }
    if (at != null && at != _at) setState(() => _at = at);
  }

  void _jump(String id) {
    final target = _keyOf(id).currentContext;
    if (target == null) return;
    setState(() => _at = id);
    unawaited(
      Scrollable.ensureVisible(
        target,
        duration: MediaQuery.disableAnimationsOf(context)
            ? Duration.zero
            : const Duration(milliseconds: 260),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final at = _at ?? widget.sections.firstOrNull?.id;
    return EcomsbdScaffold(
      child: Column(
        children: <Widget>[
          Padding(
            padding: const EdgeInsets.fromLTRB(mvPage, 8, mvPage, 8),
            child: Row(
              children: <Widget>[
                GlassBackPill(onPressed: () => Navigator.of(context).pop()),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(
                    widget.title,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: mvStrong,
                  ),
                ),
                ...widget.actions,
              ],
            ),
          ),
          Expanded(
            child: CustomScrollView(
              controller: _scroll,
              slivers: <Widget>[
                SliverPadding(
                  padding: const EdgeInsets.fromLTRB(mvPage, 0, mvPage, 14),
                  sliver: SliverToBoxAdapter(
                    child: MvColumn(children: widget.head),
                  ),
                ),
                if (widget.sections.length > 1)
                  PinnedHeaderSliver(
                    child: ColoredBox(
                      color: const Color(0xF7F4F7F9),
                      child: SizedBox(
                        width: double.infinity,
                        child: SingleChildScrollView(
                          key: const ValueKey<String>('profile-menu'),
                          scrollDirection: Axis.horizontal,
                          padding: const EdgeInsets.symmetric(
                            horizontal: mvPage,
                            vertical: 6,
                          ),
                          child: Row(
                            children: <Widget>[
                              for (final section in widget.sections)
                                Padding(
                                  padding: const EdgeInsetsDirectional.only(
                                    end: 8,
                                  ),
                                  child: _MenuChip(
                                    section.label,
                                    key: ValueKey<String>('go-${section.id}'),
                                    on: section.id == at,
                                    onTap: () => _jump(section.id),
                                  ),
                                ),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
                SliverPadding(
                  padding: const EdgeInsets.fromLTRB(mvPage, 10, mvPage, 28),
                  sliver: SliverToBoxAdapter(
                    child: MvColumn(
                      gap: 18,
                      children: <Widget>[
                        for (final section in widget.sections)
                          KeyedSubtree(
                            key: _keyOf(section.id),
                            child: section.child,
                          ),
                        ...widget.tail,
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
          ?widget.bar,
        ],
      ),
    );
  }
}

class _MenuChip extends StatelessWidget {
  const _MenuChip(
    this.label, {
    required this.on,
    required this.onTap,
    super.key,
  });

  final String label;
  final bool on;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    selected: on,
    child: Material(
      color: on ? EcomsbdColors.ink : Colors.white,
      shape: StadiumBorder(
        side: BorderSide(
          color: on ? EcomsbdColors.ink : const Color(0xFFCFD8E2),
        ),
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: EcomsbdTouch.minTarget),
          child: Center(
            widthFactor: 1,
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: Text(
                label,
                style: mvStrong.copyWith(
                  fontSize: 14,
                  color: on ? Colors.white : EcomsbdColors.ink,
                ),
              ),
            ),
          ),
        ),
      ),
    ),
  );
}

/// The price and the one button that stay in sight.
class PriceBar extends StatelessWidget {
  const PriceBar({
    required this.name,
    required this.button,
    this.price,
    this.priceNote,
    this.good = false,
    this.lead,
    super.key,
  });

  final String name;
  final String? price;
  final String? priceNote;
  final bool good;

  /// Before the words: the message button.
  final Widget? lead;
  final Widget button;

  @override
  Widget build(BuildContext context) {
    final words = Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        if (price != null)
          Text.rich(
            TextSpan(
              children: <InlineSpan>[
                TextSpan(
                  text: price,
                  style: mvPrice.copyWith(
                    color: good ? EcomsbdColors.goodInk : EcomsbdColors.ink,
                  ),
                ),
                if (priceNote != null) TextSpan(text: ' $priceNote'),
              ],
            ),
            style: mvSoft.copyWith(fontSize: 12.5),
          ),
        Text(
          name,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: mvSoft.copyWith(fontSize: 12.5),
        ),
      ],
    );
    // Large words: the button goes under the price, over the whole width.
    final large = MediaQuery.textScalerOf(context).scale(10) > 13;
    return DecoratedBox(
      key: const ValueKey<String>('price-bar'),
      decoration: const BoxDecoration(
        color: Colors.white,
        boxShadow: <BoxShadow>[
          BoxShadow(
            color: Color(0x1F10192D),
            blurRadius: 18,
            offset: Offset(0, -4),
          ),
        ],
      ),
      child: SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(mvPage, 10, mvPage, 10),
          child: large
              ? MvColumn(gap: 8, children: <Widget>[words, button])
              : Row(
                  children: <Widget>[
                    if (lead != null) ...<Widget>[
                      lead!,
                      const SizedBox(width: 10),
                    ],
                    Expanded(child: words),
                    const SizedBox(width: 10),
                    // As wide as its words, at the edge of the page.
                    ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: 180),
                      child: button,
                    ),
                  ],
                ),
        ),
      ),
    );
  }
}

/// A round button of the top bar.
class MvIconButton extends StatelessWidget {
  const MvIconButton({
    required this.icon,
    required this.label,
    required this.onPressed,
    this.filled = false,
    super.key,
  });

  final IconData icon;
  final String label;
  final VoidCallback? onPressed;
  final bool filled;

  @override
  Widget build(BuildContext context) => IconButton(
    onPressed: onPressed,
    tooltip: label,
    constraints: const BoxConstraints(
      minWidth: EcomsbdTouch.minTarget,
      minHeight: EcomsbdTouch.minTarget,
    ),
    style: IconButton.styleFrom(
      foregroundColor: EcomsbdColors.ink,
      backgroundColor: filled ? Colors.white : null,
      side: filled ? const BorderSide(color: Color(0xFFCFD8E2)) : null,
    ),
    icon: Icon(icon, size: 22),
  );
}

/// The facts of a head: two in a row.
class MvFacts extends StatelessWidget {
  const MvFacts(this.facts, {super.key});

  final List<(String value, String label)> facts;

  @override
  Widget build(BuildContext context) => MvColumn(
    gap: 8,
    children: <Widget>[
      for (var i = 0; i < facts.length; i += 2)
        MvEqualRow(
          children: <Widget>[
            for (final (value, label) in facts.skip(i).take(2))
              MvBox(value: value, label: label),
          ],
        ),
    ],
  );
}

class MvTags extends StatelessWidget {
  const MvTags({
    this.good = const <String>[],
    this.plain = const <String>[],
    super.key,
  });

  final List<String> plain;

  /// Earned: a tick and green.
  final List<String> good;

  @override
  Widget build(BuildContext context) => Wrap(
    spacing: 8,
    runSpacing: 8,
    children: <Widget>[
      for (final (text, earned) in <(String, bool)>[
        for (final tag in plain) (tag, false),
        for (final tag in good) (tag, true),
      ])
        DecoratedBox(
          decoration: ShapeDecoration(
            color: earned ? EcomsbdColors.goodSoft : const Color(0xFFEDF1F5),
            shape: const StadiumBorder(),
          ),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 5),
            child: Text(
              earned ? '✓ $text' : text,
              style: mvStrong.copyWith(
                fontSize: 13,
                color: earned ? EcomsbdColors.goodInk : EcomsbdColors.ink,
              ),
            ),
          ),
        ),
    ],
  );
}

/// Label and value lines of "About".
class MvAboutRows extends StatelessWidget {
  const MvAboutRows(this.rows, {super.key});

  final List<(String label, String value)> rows;

  @override
  Widget build(BuildContext context) => MvColumn(
    gap: 10,
    children: <Widget>[
      for (final (label, value) in rows)
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(label, style: mvSoft),
            Text(value, style: mvStrong),
          ],
        ),
    ],
  );
}

/// `false`: nothing on the phone could open it.
Future<bool> openLink(String url) async {
  final uri = Uri.tryParse(url);
  if (uri == null || !uri.isScheme('https')) return false;
  try {
    return await launchUrl(uri, mode: LaunchMode.externalApplication);
  } on PlatformException {
    return false;
  }
}

// ------------------------------------------------------------- intro video ---

/// A creator's intro video: their photo with a play mark. A tap opens the video in YouTube,
/// from the id alone. Nothing for an id that is not one.
class IntroPoster extends StatefulWidget {
  const IntroPoster({required this.youtubeId, required this.photo, super.key});

  final String youtubeId;
  final String? photo;

  static bool valid(Object? id) =>
      id is String && RegExp(r'^[A-Za-z0-9_-]{11}$').hasMatch(id);

  @override
  State<IntroPoster> createState() => _IntroPosterState();
}

class _IntroPosterState extends State<IntroPoster> {
  bool _failed = false;

  Future<void> _open() async {
    final opened = await openLink(
      'https://www.youtube.com/watch?v=${widget.youtubeId}',
    );
    if (mounted) setState(() => _failed = !opened);
  }

  @override
  Widget build(BuildContext context) {
    if (!IntroPoster.valid(widget.youtubeId)) return const SizedBox.shrink();
    return MvColumn(
      gap: 6,
      children: <Widget>[
        ClipRRect(
          borderRadius: const BorderRadius.all(Radius.circular(14)),
          child: ColoredBox(
            color: EcomsbdColors.cell,
            child: VideoPoster(
              key: const ValueKey<String>('intro-video'),
              poster: widget.photo,
              title: context.mv('mv.intro.title'),
              onTap: () => unawaited(_open()),
            ),
          ),
        ),
        Text(context.mv('mv.intro.watch'), style: EcomsbdType.caption),
        if (_failed)
          MvNote(
            context.mv('mv.intro.noYoutube'),
            key: const ValueKey<String>('intro-not-opened'),
            bad: true,
          ),
      ],
    );
  }
}

// ------------------------------------------------------------------ reviews ---

/// Shows [child] once the reader comes near: its read waits until then (D13).
class MvWhenNear extends StatefulWidget {
  const MvWhenNear({required this.child, this.height = 120, super.key});

  final Widget child;
  final double height;

  @override
  State<MvWhenNear> createState() => _MvWhenNearState();
}

class _MvWhenNearState extends State<MvWhenNear> {
  ScrollPosition? _position;
  bool _near = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final position = Scrollable.maybeOf(context)?.position;
    if (!identical(position, _position)) {
      _position?.removeListener(_check);
      _position = position?..addListener(_check);
    }
    WidgetsBinding.instance.addPostFrameCallback((_) => _check());
  }

  @override
  void dispose() {
    _position?.removeListener(_check);
    super.dispose();
  }

  void _check() {
    if (!mounted || _near) return;
    final box = context.findRenderObject();
    if (box is! RenderBox || !box.attached || !box.hasSize) return;
    if (box.localToGlobal(Offset.zero).dy <
        MediaQuery.sizeOf(context).height + 300) {
      _position?.removeListener(_check);
      setState(() => _near = true);
    }
  }

  @override
  Widget build(BuildContext context) =>
      _near ? widget.child : SizedBox(height: widget.height);
}

/// What the other side wrote after finished work: the average, the bars, what is said most,
/// then ten reviews at a time.
class ReviewBlock extends ConsumerStatefulWidget {
  const ReviewBlock({
    required this.path,
    required this.title,
    this.none = 'mv.p.noReviews',
    super.key,
  });

  final String path;
  final String title;

  /// What an empty list says.
  final String none;

  @override
  ConsumerState<ReviewBlock> createState() => _ReviewBlockState();
}

class _ReviewBlockState extends ConsumerState<ReviewBlock> {
  final List<ReaderPage> _pages = <ReaderPage>[];
  bool _busy = true;
  Object? _error;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    if (_pages.isNotEmpty || _error != null) {
      setState(() {
        _busy = true;
        _error = null;
      });
    }
    try {
      final page = await ref
          .read(trustRepositoryProvider)
          .about(widget.path, cursor: _pages.lastOrNull?.next);
      if (!mounted) return;
      setState(() {
        _pages.add(page);
        _busy = false;
      });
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
    final first = _pages.firstOrNull;
    return MvPanel(
      key: const ValueKey<String>('reviews-block'),
      children: <Widget>[
        MvHead(widget.title),
        if (first == null && _busy) const MvWait(height: 120),
        if (first != null && first.count == 0)
          Text(context.mv(widget.none), style: mvSoft),
        if (first != null && first.count > 0) ...<Widget>[
          _Summary(first),
          if (first.tagCounts.isNotEmpty)
            MvTags(
              good: <String>[
                for (final MapEntry(key: tag, value: n)
                    in first.tagCounts.entries)
                  if (context.maybe('trust.tag.$tag') case final String text)
                    '$text ${context.digits(n)}',
              ],
            ),
          for (final page in _pages)
            for (final review in page.items) _Review(review),
        ],
        if (_error != null) MvError(_error!, onRetry: () => unawaited(_load())),
        if (_pages.lastOrNull?.next != null)
          MvButton(
            context.mv('mv.p.moreReviews'),
            key: const ValueKey<String>('more-reviews'),
            onPressed: _busy ? null : () => unawaited(_load()),
          ),
      ],
    );
  }
}

class _Summary extends StatelessWidget {
  const _Summary(this.page);

  final ReaderPage page;

  @override
  Widget build(BuildContext context) => MvColumn(
    gap: 12,
    children: <Widget>[
      Row(
        children: <Widget>[
          Text(
            context.digits(page.average ?? ''),
            style: EcomsbdType.screenTitle.copyWith(fontSize: 38),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                MvStars(double.tryParse(page.average ?? '') ?? 0),
                Text(
                  context.mv('mv.p.afterWork', <String, Object?>{
                    'n': page.count,
                  }),
                  style: mvSoft,
                ),
              ],
            ),
          ),
        ],
      ),
      Column(
        children: <Widget>[
          for (final MapEntry(key: stars, value: n) in page.bars.entries)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 3),
              child: Row(
                children: <Widget>[
                  SizedBox(
                    width: 22,
                    child: Text(
                      context.digits(stars),
                      style: mvStrong.copyWith(fontSize: 13),
                    ),
                  ),
                  Expanded(
                    child: ClipRRect(
                      borderRadius: EcomsbdRadii.round,
                      child: LinearProgressIndicator(
                        value: page.count == 0
                            ? 0
                            : (n / page.count).clamp(0, 1),
                        minHeight: 8,
                        color: EcomsbdColors.star,
                        backgroundColor: EcomsbdColors.trackLight,
                        semanticsLabel: context.mv(
                          'mv.stars',
                          <String, Object?>{'rating': context.digits(stars)},
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(width: 10),
                  Text(context.digits(n), style: mvSoft.copyWith(fontSize: 13)),
                ],
              ),
            ),
        ],
      ),
    ],
  );
}

class MvStars extends StatelessWidget {
  const MvStars(this.stars, {this.size = 18, super.key});

  final double stars;
  final double size;

  @override
  Widget build(BuildContext context) => Semantics(
    label: context.mv('mv.stars', <String, Object?>{
      'rating': context.digits(
        stars == stars.roundToDouble() ? stars.round() : stars,
      ),
    }),
    child: ExcludeSemantics(
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          for (var i = 1; i <= 5; i += 1)
            Icon(
              Icons.star_rounded,
              size: size,
              color: i <= stars.round()
                  ? EcomsbdColors.star
                  : const Color(0xFFD5DDE6),
            ),
        ],
      ),
    ),
  );
}

class _Review extends StatelessWidget {
  const _Review(this.review);

  final ReaderReview review;

  @override
  Widget build(BuildContext context) {
    final month =
        '${review.month.year}-${review.month.month.toString().padLeft(2, '0')}';
    return MvColumn(
      gap: 7,
      children: <Widget>[
        const Divider(height: 1, color: EcomsbdColors.line),
        MvStars(review.stars.toDouble(), size: 16),
        Text(
          context.reviewer(
            bySeller: review.byShop,
            month: month,
            category: review.category,
          ),
          style: mvStrong.copyWith(fontSize: 13.5),
        ),
        if (review.text case final String text when text.isNotEmpty)
          Text(text, style: mvBody),
        if (review.textHidden)
          Text(context.tr('trust.textHidden'), style: mvSoft),
        if (review.tags.isNotEmpty)
          MvTags(
            plain: <String>[
              for (final tag in review.tags) ?context.maybe('trust.tag.$tag'),
            ],
          ),
        if (review.reply case final String reply when reply.isNotEmpty)
          MvNote('${context.mv('mv.p.reply')} $reply'),
      ],
    );
  }
}
