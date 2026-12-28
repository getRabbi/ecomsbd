import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/market/market_v2.dart';
import '../../design/tokens.dart';
import 'creator_actions.dart';
import 'creator_profile_screen.dart';
import 'mv_ui.dart';

/// One creator, the same card on Home, Creators and "People also look at". Every number is
/// the API's; what is not known is not drawn, nor its label (D1).
class CreatorCard extends ConsumerWidget {
  const CreatorCard(
    this.subject, {
    this.format,
    this.why,
    this.quote = false,
    this.compare,
    this.footer,
    this.onOpen,
    super.key,
  });

  final Subject subject;

  /// The format picked on the tiles: the price box is about it.
  final String? format;

  /// The first reason of the match, in words.
  final String? why;

  /// The newest review's words (the Creators page).
  final bool quote;
  final ({bool on, bool full, VoidCallback toggle})? compare;
  final Widget? footer;
  final VoidCallback? onOpen;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final creator = subject.creator;
    final where = context.whereabouts(creator);
    final price = shownPrice(creator, format: format);
    final problem = ref.watch(creatorActionsProvider).problems[creator.handle];
    final review = quote ? creator.review : null;
    void open() {
      onOpen?.call();
      unawaited(
        openMv<void>(context, CreatorProfileScreen(handle: creator.handle)),
      );
    }

    return MvPhotoCard(
      key: ValueKey<String>('creator-${creator.handle}'),
      photoHeight: 226,
      onPhoto: open,
      label: creator.name,
      photo: <Widget>[
        MvPhoto(
          name: creator.name,
          url: creator.photo,
          niche: creator.niches.firstOrNull,
        ),
        const MvShade(),
        if (platformLabel(creator.platform).isNotEmpty)
          Positioned(left: 12, top: 12, child: PlatformPill(creator.platform)),
        Positioned(
          left: 14,
          right: 14,
          bottom: 12,
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: <Widget>[
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    MvName(
                      creator.name,
                      verified: creator.verified,
                      style: mvTitle.copyWith(
                        fontSize: 20,
                        color: Colors.white,
                      ),
                    ),
                    if (where.isNotEmpty)
                      Text(
                        where,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: mvSoft.copyWith(color: Colors.white),
                      ),
                  ],
                ),
              ),
              if (price != null) ...<Widget>[
                const SizedBox(width: 10),
                PriceBox(price),
              ],
            ],
          ),
        ),
        Positioned(right: 4, top: 4, child: SaveMark(subject)),
      ],
      body: <Widget>[
        CreatorNumbers(creator),
        TrustStrip(creator),
        if (review != null)
          Text.rich(
            TextSpan(
              children: <InlineSpan>[
                TextSpan(text: '“${review.text}” '),
                TextSpan(
                  text: context.reviewer(
                    bySeller: review.bySeller,
                    month: review.month,
                    category: review.category,
                  ),
                  style: const TextStyle(color: EcomsbdColors.soft),
                ),
              ],
            ),
            maxLines: 4,
            overflow: TextOverflow.ellipsis,
            style: mvBody.copyWith(fontSize: 13.5),
          ),
        if (why != null) MvWhy(why!),
        if (compare case final compare?)
          _CompareTick(name: creator.name, compare: compare),
        if (problem != null) MvError(problem),
        MvButtonRow(
          children: <Widget>[
            MvButton(context.mv('mv.viewProfile'), onPressed: open),
            InviteButton(subject, name: 'invite-${creator.handle}'),
          ],
        ),
        ?footer,
      ],
    );
  }
}

/// The frame of a creator's or a deal's card: a photo with words on it, then the facts.
class MvPhotoCard extends StatelessWidget {
  const MvPhotoCard({
    required this.photoHeight,
    required this.photo,
    required this.body,
    required this.onPhoto,
    required this.label,
    super.key,
  });

  final double photoHeight;
  final List<Widget> photo;
  final List<Widget> body;
  final VoidCallback onPhoto;
  final String label;

  @override
  Widget build(BuildContext context) {
    // Large words need a taller photo: they sit on it.
    final grow = MediaQuery.textScalerOf(context).scale(100) / 100;
    return DecoratedBox(
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: EcomsbdRadii.row,
        border: Border.all(color: const Color(0x1410192D)),
      ),
      child: ClipRRect(
        borderRadius: EcomsbdRadii.row,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            Semantics(
              button: true,
              label: label,
              child: GestureDetector(
                onTap: onPhoto,
                child: SizedBox(
                  height: photoHeight * (1 + (grow - 1) * 0.6),
                  child: Stack(fit: StackFit.expand, children: photo),
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.all(14),
              child: MvColumn(
                gap: 12,
                // A part that has nothing to say takes no room.
                children: <Widget>[
                  for (final part in body)
                    if (part is! MvMaybe || (part as MvMaybe).shown) part,
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// A part of a card that may have nothing to say.
abstract interface class MvMaybe {
  bool get shown;
}

class PlatformPill extends StatelessWidget {
  const PlatformPill(this.code, {super.key});

  final String? code;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: const ShapeDecoration(
      color: Color(0xF0FFFFFF),
      shape: StadiumBorder(),
    ),
    child: Padding(
      padding: const EdgeInsets.fromLTRB(5, 4, 11, 4),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          PlatformMark(code),
          const SizedBox(width: 6),
          Text(
            platformLabel(code),
            style: EcomsbdType.chip.copyWith(
              fontSize: 12.5,
              color: EcomsbdColors.ink,
            ),
          ),
        ],
      ),
    ),
  );
}

/// "Reel ৳3,500", or that this creator does not offer the picked format.
class PriceBox extends StatelessWidget {
  const PriceBox(this.price, {super.key});

  final ShownPrice price;

  @override
  Widget build(BuildContext context) => Container(
    constraints: const BoxConstraints(maxWidth: 132),
    padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 7),
    decoration: const BoxDecoration(
      color: Color(0xF5FFFFFF),
      borderRadius: BorderRadius.all(Radius.circular(11)),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.end,
      children: <Widget>[
        Text(
          price.format == null
              ? context.mv('mv.from')
              : context.format(price.format!),
          textAlign: TextAlign.end,
          style: mvSoft.copyWith(fontSize: 12, height: 1.2),
        ),
        Text(
          price.paisa == null
              ? context.mv('mv.notOffered')
              : context.taka(price.paisa!),
          textAlign: TextAlign.end,
          style: price.paisa == null
              ? mvStrong.copyWith(fontSize: 13)
              : mvPrice.copyWith(fontSize: 17),
        ),
      ],
    ),
  );
}

class SaveMark extends ConsumerWidget {
  const SaveMark(this.subject, {this.onPhoto = true, super.key});

  final Subject subject;
  final bool onPhoto;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final saved = ref.watch(creatorActionsProvider).isSaved(subject);
    return Semantics(
      toggled: saved,
      child: IconButton(
        key: ValueKey<String>('save-${subject.handle}'),
        onPressed: () => unawaited(saveCreator(context, ref, subject)),
        tooltip: context.mv(
          saved ? 'mv.savedName' : 'mv.saveName',
          <String, Object?>{'name': subject.creator.name},
        ),
        constraints: const BoxConstraints(
          minWidth: EcomsbdTouch.minTarget,
          minHeight: EcomsbdTouch.minTarget,
        ),
        icon: CircleAvatar(
          radius: 18,
          backgroundColor: onPhoto
              ? const Color(0xF0FFFFFF)
              : EcomsbdColors.cell,
          child: Icon(
            saved ? Icons.bookmark_rounded : Icons.bookmark_border_rounded,
            size: 21,
            color: saved ? MvSideScope.of(context).ink : EcomsbdColors.ink,
          ),
        ),
      ),
    );
  }
}

/// Followers, usual views, engagement; a missing one is left out (D1).
class CreatorNumbers extends StatelessWidget implements MvMaybe {
  const CreatorNumbers(this.creator, {super.key});

  final CreatorModel creator;

  @override
  bool get shown =>
      (creator.followers ?? 0) > 0 ||
      (creator.views ?? 0) > 0 ||
      (creator.engagementBps ?? 0) > 0;

  @override
  Widget build(BuildContext context) {
    final cells = <(String, String)>[
      if ((creator.followers ?? 0) > 0)
        ('mv.followers', context.short(creator.followers!)),
      if ((creator.views ?? 0) > 0) ('mv.views', context.short(creator.views!)),
      if ((creator.engagementBps ?? 0) > 0)
        ('mv.eng', context.percent(creator.engagementBps!)),
    ];
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        for (final (label, value) in cells)
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                Text(value, style: mvPrice.copyWith(fontSize: 17)),
                Text(context.mv(label), style: mvSoft.copyWith(fontSize: 12.5)),
              ],
            ),
          ),
      ],
    );
  }
}

/// ★ rating (n) · delivered band · on time; only what is known.
class TrustStrip extends StatelessWidget implements MvMaybe {
  const TrustStrip(this.creator, {super.key});

  final CreatorModel creator;

  bool get _rated => creator.rating != null && creator.reviews > 0;

  @override
  bool get shown => _rated || creator.band != null || creator.onTimeBps != null;

  @override
  Widget build(BuildContext context) => MvStrip(
    children: <Widget>[
      if (_rated)
        MvRating(
          rating: creator.rating!,
          count: context.digits(creator.reviews),
        ),
      if (creator.band != null)
        _bold(context.digits(creator.band), context.mv('mv.delivered')),
      if (creator.onTimeBps != null)
        _bold(context.percent(creator.onTimeBps!), context.mv('mv.onTime')),
    ],
  );

  static Widget _bold(String value, String words) => Text.rich(
    TextSpan(
      children: <InlineSpan>[
        TextSpan(
          text: value,
          style: const TextStyle(fontWeight: FontWeight.w800),
        ),
        TextSpan(text: ' $words'),
      ],
    ),
    style: mvBody.copyWith(fontSize: 13.5),
  );
}

/// The grey strip of short facts.
class MvStrip extends StatelessWidget {
  const MvStrip({required this.children, super.key});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Container(
    width: double.infinity,
    padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
    decoration: const BoxDecoration(
      color: EcomsbdColors.cell,
      borderRadius: BorderRadius.all(Radius.circular(11)),
    ),
    child: Wrap(spacing: 14, runSpacing: 4, children: children),
  );
}

class _CompareTick extends StatelessWidget {
  const _CompareTick({required this.name, required this.compare});

  final String name;
  final ({bool on, bool full, VoidCallback toggle}) compare;

  @override
  Widget build(BuildContext context) {
    final can = compare.on || !compare.full;
    return Semantics(
      label: context.mv('mv.x.compareName', <String, Object?>{'name': name}),
      checked: compare.on,
      enabled: can,
      excludeSemantics: true,
      onTap: can ? compare.toggle : null,
      child: InkWell(
        onTap: can ? compare.toggle : null,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: EcomsbdTouch.minTarget),
          child: Row(
            children: <Widget>[
              Checkbox(
                value: compare.on,
                activeColor: EcomsbdColors.ink,
                onChanged: can ? (_) => compare.toggle() : null,
              ),
              Expanded(
                child: Text(context.mv('mv.x.compare'), style: mvStrong),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
