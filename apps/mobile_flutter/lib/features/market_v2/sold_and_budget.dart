import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../data/market/market_v2.dart';
import '../../data/market/market_v2_api.dart';
import '../../design/tokens.dart';
import '../seller/seller_go.dart' show openCreator;
import 'mv_ui.dart';

/// Two ways to a creator that are no search: videos that sold, and a budget.

const int _row = 3;

/// A block whose route an older API does not know is left out, never an error.
bool notThere(Object? error) =>
    error is ApiError && error.code == ApiErrorCode.notFound;

/// Posts whose orders were delivered, as a band; never the shop, never the count (D2).
class SoldVideos extends StatelessWidget {
  const SoldVideos(this.items, {super.key});

  final List<SoldVideo> items;

  @override
  Widget build(BuildContext context) => MvColumn(
    key: const ValueKey<String>('sold-videos'),
    children: <Widget>[
      MvHead(context.mv('mv.s.title'), sub: context.mv('mv.s.sub')),
      MvRail(
        children: <Widget>[
          for (final item in items.take(6)) _tile(context, item),
        ],
      ),
    ],
  );

  Widget _tile(BuildContext context, SoldVideo item) {
    final grow = MediaQuery.textScalerOf(context).scale(100) / 100;
    final by = <String>[
      item.by.name,
      platformLabel(item.platform),
    ].where((part) => part.isNotEmpty).join(' · ');
    return Semantics(
      button: true,
      child: GestureDetector(
        onTap: item.by.handle == null
            ? null
            : () => openCreator(context, item.by.handle!),
        child: ClipRRect(
          borderRadius: const BorderRadius.all(Radius.circular(16)),
          child: SizedBox(
            width: 172,
            height: 272 * (1 + (grow - 1) * 0.4),
            child: Stack(
              fit: StackFit.expand,
              children: <Widget>[
                MvPhoto(
                  name: item.by.name,
                  url: item.by.imageUrl,
                  niche: item.by.category,
                ),
                const MvShade(),
                const Positioned(
                  left: 12,
                  top: 12,
                  child: CircleAvatar(
                    radius: 17,
                    backgroundColor: Color(0xF0FFFFFF),
                    child: Icon(
                      Icons.play_arrow_rounded,
                      size: 21,
                      color: EcomsbdColors.ink,
                    ),
                  ),
                ),
                Positioned(
                  left: 12,
                  right: 12,
                  bottom: 12,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: <Widget>[
                      Text(
                        context.digits(item.band),
                        style: EcomsbdType.screenTitle.copyWith(
                          color: Colors.white,
                        ),
                      ),
                      Text(
                        context.mv('mv.s.unit', <String, Object?>{
                          'n': item.days,
                        }),
                        style: mvStrong.copyWith(
                          fontSize: 13,
                          color: Colors.white,
                        ),
                      ),
                      Text(
                        by,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: mvSoft.copyWith(
                          fontSize: 12.5,
                          color: Colors.white,
                        ),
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
  }
}

/// "What can your budget get?": at most three creators, each with the fee in the price (D10).
class BudgetFinder extends ConsumerStatefulWidget {
  const BudgetFinder({super.key});

  @override
  ConsumerState<BudgetFinder> createState() => _BudgetFinderState();
}

class _BudgetFinderState extends ConsumerState<BudgetFinder> {
  /// The slider rests this long before the API is asked again.
  static const Duration _rest = Duration(milliseconds: 350);

  Timer? _timer;
  int _taka = budgetStart;
  int _asked = budgetStart;
  List<BudgetRow>? _rows;

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  void _move(double value) {
    setState(() => _taka = (value / budgetStep).round() * budgetStep);
    _timer?.cancel();
    _timer = Timer(_rest, () {
      if (mounted) setState(() => _asked = _taka);
    });
  }

  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(budgetProvider(_asked * 100));
    if (notThere(answer.error)) return const SizedBox.shrink();
    final waiting = !answer.hasValue && !answer.hasError;
    // The last answer stays while the next one is on its way.
    if (answer.hasValue) _rows = answer.value;
    final rows = _rows;
    final sum = context.taka(_taka * 100);
    final soft = mvSoft.copyWith(color: const Color(0xFFC7D3E0));
    return MvPanel(
      key: const ValueKey<String>('budget-finder'),
      color: EcomsbdColors.navyMid,
      children: <Widget>[
        MvHead(context.mv('mv.b.title'), color: Colors.white),
        Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: <Widget>[
            Wrap(
              alignment: WrapAlignment.spaceBetween,
              crossAxisAlignment: WrapCrossAlignment.center,
              spacing: 10,
              children: <Widget>[
                Text(context.mv('mv.b.label'), style: soft),
                Text(
                  sum,
                  style: EcomsbdType.screenTitle.copyWith(color: Colors.white),
                ),
              ],
            ),
            Semantics(
              label: context.mv('mv.b.label'),
              child: SliderTheme(
                data: SliderTheme.of(context).copyWith(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 10,
                    vertical: 14,
                  ),
                  activeTrackColor: EcomsbdColors.orange,
                  inactiveTrackColor: const Color(0x4DFFFFFF),
                  thumbColor: EcomsbdColors.orange,
                  overlayColor: const Color(0x33FF4F0A),
                  tickMarkShape: SliderTickMarkShape.noTickMark,
                ),
                child: Slider(
                  key: const ValueKey<String>('budget-slider'),
                  min: budgetMin.toDouble(),
                  max: budgetMax.toDouble(),
                  divisions: (budgetMax - budgetMin) ~/ budgetStep,
                  value: _taka.toDouble(),
                  semanticFormatterCallback: (value) =>
                      context.taka(value.round() * 100),
                  onChanged: _move,
                ),
              ),
            ),
          ],
        ),
        if (answer.hasError && !waiting)
          MvError(
            answer.error!,
            onRetry: () => ref.invalidate(budgetProvider(_asked * 100)),
          ),
        if (rows == null && waiting)
          for (var i = 0; i < _row; i += 1)
            const DecoratedBox(
              decoration: BoxDecoration(
                color: EcomsbdColors.navyHeroUpper,
                borderRadius: BorderRadius.all(Radius.circular(12)),
              ),
              child: SizedBox(height: 72),
            ),
        if (rows != null)
          Opacity(
            opacity: waiting || _taka != _asked ? 0.6 : 1,
            child: MvColumn(
              gap: 8,
              children: <Widget>[
                for (final row in rows.take(_row)) _creator(context, row, soft),
                if (rows.isEmpty)
                  Text(
                    context.mv('mv.b.none'),
                    style: mvBody.copyWith(color: Colors.white),
                  ),
              ],
            ),
          ),
        Text(context.mv('mv.b.note'), style: soft.copyWith(fontSize: 12.5)),
      ],
    );
  }

  Widget _creator(BuildContext context, BudgetRow row, TextStyle soft) {
    final creator = row.creator;
    final pack = row.package;
    final total = context.taka(row.totalPaisa);
    final views = row.views ?? 0;
    return Material(
      color: EcomsbdColors.navyHeroUpper,
      borderRadius: const BorderRadius.all(Radius.circular(12)),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        key: ValueKey<String>('budget-${creator.handle}'),
        onTap: () => openCreator(context, creator.handle, packageId: pack.id),
        child: Padding(
          padding: const EdgeInsets.all(9),
          child: Row(
            children: <Widget>[
              MvThumb(
                name: creator.name,
                url: creator.photo,
                niche: creator.niches.firstOrNull,
                size: 48,
              ),
              const SizedBox(width: 11),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Text(
                      context.mv('mv.b.by', <String, Object?>{
                        'format': pack.title ?? context.format(pack.format),
                        'name': creator.name,
                      }),
                      style: mvStrong.copyWith(
                        fontSize: 14,
                        color: Colors.white,
                      ),
                    ),
                    if (views > 0)
                      Text(
                        context.mv('mv.b.views', <String, Object?>{
                          'n': context.short(views),
                        }),
                        style: soft.copyWith(fontSize: 12.5),
                      ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              Text(
                total,
                semanticsLabel: context.mv('mv.b.total', <String, Object?>{
                  'n': total,
                }),
                style: mvPrice.copyWith(fontSize: 16, color: Colors.white),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
