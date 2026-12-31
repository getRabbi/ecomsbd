import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/market/market_v2.dart';
import '../../design/tokens.dart';
import 'creator_actions.dart';
import 'mv_ui.dart';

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
