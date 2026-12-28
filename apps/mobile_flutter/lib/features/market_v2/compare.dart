import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/market/market_v2.dart';
import '../../data/market/market_v2_api.dart';
import '../../design/tokens.dart';
import 'creator_actions.dart';
import 'mv_ui.dart';

/// Side by side a phone has room for three.
const int phoneCompare = 3;

/// The dark bar at the bottom while creators are picked, and the table it opens.
class CompareTray extends StatelessWidget {
  const CompareTray({
    required this.picked,
    required this.format,
    required this.onClear,
    super.key,
  });

  final List<CreatorModel> picked;
  final String? format;
  final VoidCallback onClear;

  @override
  Widget build(BuildContext context) => Material(
    key: const ValueKey<String>('compare-tray'),
    color: EcomsbdColors.ink,
    elevation: 6,
    borderRadius: const BorderRadius.all(Radius.circular(14)),
    child: Padding(
      padding: const EdgeInsets.fromLTRB(12, 8, 4, 8),
      child: Row(
        children: <Widget>[
          ExcludeSemantics(
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                for (final (i, creator) in picked.indexed)
                  Align(
                    widthFactor: i == picked.length - 1 ? 1 : 0.65,
                    child: MvFace(
                      name: creator.name,
                      url: creator.photo,
                      niche: creator.niches.firstOrNull,
                      size: 36,
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Semantics(
              liveRegion: true,
              child: Text(
                picked.length > 1
                    ? context.mv('mv.x.picked', <String, Object?>{
                        'n': picked.length,
                      })
                    : context.mv('mv.x.onlyOne'),
                style: mvStrong.copyWith(fontSize: 13.5, color: Colors.white),
              ),
            ),
          ),
          if (picked.length > 1) ...<Widget>[
            const SizedBox(width: 8),
            MvButton.main(
              context.mv('mv.x.compare'),
              key: const ValueKey<String>('compare-open'),
              onPressed: () => unawaited(
                showMvSheet<void>(
                  context,
                  title: context.mv('mv.x.compareTitle'),
                  builder: (_) => _CompareTable(
                    handles: <String>[for (final c in picked) c.handle],
                    format: format,
                  ),
                ),
              ),
            ),
          ],
          IconButton(
            key: const ValueKey<String>('compare-clear'),
            onPressed: onClear,
            tooltip: context.mv('mv.x.clear'),
            color: Colors.white,
            constraints: const BoxConstraints(
              minWidth: EcomsbdTouch.minTarget,
              minHeight: EcomsbdTouch.minTarget,
            ),
            icon: const Icon(Icons.close_rounded),
          ),
        ],
      ),
    ),
  );
}

/// The same creators in one table; green is the better number of a row.
class _CompareTable extends ConsumerWidget {
  const _CompareTable({required this.handles, required this.format});

  final List<String> handles;
  final String? format;

  String _text(
    BuildContext context,
    CompareKey key,
    num value,
    CompareCard c,
  ) => switch (key) {
    CompareKey.price || CompareKey.cpm => context.taka(value.round()),
    CompareKey.followers || CompareKey.views => context.short(value.round()),
    CompareKey.onTime ||
    CompareKey.engagement => context.percent(value.round()),
    // The band and the rating as the API writes them.
    CompareKey.delivered => context.digits(c.creator.band),
    CompareKey.rating => context.digits(c.creator.rating),
  };

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final key = handles.join(',');
    final answer = ref.watch(compareProvider(key));
    final cards = answer.valueOrNull;
    if (cards == null) {
      return answer.hasError
          ? MvError(
              answer.error!,
              onRetry: () => ref.invalidate(compareProvider(key)),
            )
          : const MvWait(height: 320);
    }
    final about = compareFormat(cards, format);
    final large = MediaQuery.textScalerOf(context).scale(100) / 100;
    final first = 100 * large.clamp(1.0, 1.4);
    Widget cell(Widget child) => Padding(
      padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 10),
      child: child,
    );
    Widget label(String text) =>
        cell(Text(text, style: mvBody.copyWith(fontSize: 13.5)));
    return MvColumn(
      key: const ValueKey<String>('compare-table'),
      children: <Widget>[
        // Two creators fill the sheet; the third goes sideways.
        LayoutBuilder(
          builder: (context, box) => SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Table(
              defaultColumnWidth: FixedColumnWidth(
                math.max(
                  112 * large.clamp(1.0, 1.5),
                  (box.maxWidth - first) / cards.length,
                ),
              ),
              columnWidths: <int, TableColumnWidth>{0: FixedColumnWidth(first)},
              defaultVerticalAlignment: TableCellVerticalAlignment.middle,
              border: const TableBorder(
                horizontalInside: BorderSide(color: EcomsbdColors.line),
              ),
              children: <TableRow>[
                TableRow(
                  children: <Widget>[
                    label(about == null ? '' : context.format(about)),
                    for (final card in cards)
                      cell(
                        Column(
                          children: <Widget>[
                            MvThumb(
                              name: card.creator.name,
                              url: card.creator.photo,
                              niche: card.creator.niches.firstOrNull,
                            ),
                            const SizedBox(height: 6),
                            Text(
                              card.creator.name,
                              textAlign: TextAlign.center,
                              style: mvStrong.copyWith(fontSize: 13.5),
                            ),
                            Text(
                              context.whereabouts(card.creator),
                              textAlign: TextAlign.center,
                              style: mvSoft.copyWith(fontSize: 12.5),
                            ),
                          ],
                        ),
                      ),
                  ],
                ),
                for (final row in compareRows(cards, about))
                  TableRow(
                    children: <Widget>[
                      label(context.mv('mv.x.row.${row.key.name}')),
                      for (final (i, card) in cards.indexed)
                        cell(
                          Center(
                            child: row.values[i] == null
                                ? Text(
                                    context.mv(
                                      row.key == CompareKey.price
                                          ? 'mv.notOffered'
                                          : 'mv.x.unknown',
                                    ),
                                    textAlign: TextAlign.center,
                                    style: mvSoft.copyWith(fontSize: 13),
                                  )
                                : MvPill(
                                    _text(
                                      context,
                                      row.key,
                                      row.values[i]!,
                                      card,
                                    ),
                                    good: row.best[i],
                                    bare: !row.best[i],
                                  ),
                          ),
                        ),
                    ],
                  ),
                TableRow(
                  children: <Widget>[
                    const SizedBox.shrink(),
                    for (final card in cards)
                      cell(
                        InviteButton(
                          Subject(card.creator),
                          name: 'compare-${card.creator.handle}',
                        ),
                      ),
                  ],
                ),
              ],
            ),
          ),
        ),
        Text(context.mv('mv.x.green'), style: mvSoft),
      ],
    );
  }
}
