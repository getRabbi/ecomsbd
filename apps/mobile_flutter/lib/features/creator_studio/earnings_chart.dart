import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/market/earnings_series.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../market_v2/mv_ui.dart';
import 'studio_page.dart';

/// What was earned in a period, as a running total (`PhoneEarnings`): the sum, the change
/// against the period before, the line, and the two parts it is made of.
class PerformanceCard extends ConsumerStatefulWidget {
  const PerformanceCard({super.key});

  @override
  ConsumerState<PerformanceCard> createState() => _PerformanceCardState();
}

class _PerformanceCardState extends ConsumerState<PerformanceCard> {
  String _range = '30';

  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(earningsSeriesProvider(_range));
    final series = answer.valueOrNull;
    // A server that does not know the question yet: no chart rather than an error.
    if (answer.hasValue && series == null) return const SizedBox.shrink();
    return MvPanel(
      key: const ValueKey<String>('earnings-performance'),
      children: <Widget>[
        Semantics(
          label: context.tr('se.period'),
          container: true,
          explicitChildNodes: true,
          child: Wrap(
            spacing: 8,
            runSpacing: 8,
            children: <Widget>[
              for (final range in earnRanges)
                MvChip(
                  context.digits(context.tr('se.range.$range')),
                  key: ValueKey<String>('range-$range'),
                  on: range == _range,
                  onTap: () => setState(() => _range = range),
                ),
            ],
          ),
        ),
        if (series != null)
          ..._body(context, series)
        else if (answer.hasError)
          MvError(
            answer.error!,
            onRetry: () => ref.invalidate(earningsSeriesProvider(_range)),
          )
        else
          const MvWait(height: 330),
      ],
    );
  }

  List<Widget> _body(BuildContext context, EarningsSeries series) {
    final from = _dhaka(series.from);
    final title = _range == 'all'
        ? from == null
              ? context.tr('se.earned.allPlain')
              : context.mv('se.earned.all', <String, Object?>{
                  'month': context.month(series.from!.substring(0, 7)),
                })
        : context.digits(context.tr('se.earned.$_range'));
    final total = context.taka(series.totals.totalPaisa);
    final change = series.change;
    final before = series.beforePaisa;
    final split = splitOf(series.totals);
    return <Widget>[
      Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(title, style: mvSoft),
          Text(
            total,
            key: const ValueKey<String>('earned-sum'),
            style: EcomsbdType.screenTitle.copyWith(
              fontSize: 30,
              color: EcomsbdColors.ink,
            ),
          ),
          if (change != null)
            Text.rich(
              TextSpan(
                children: <InlineSpan>[
                  TextSpan(
                    text: context.digits(
                      '${change > 0
                          ? '+'
                          : change < 0
                          ? '−'
                          : ''}${change.abs()}% ',
                    ),
                    style: TextStyle(
                      fontWeight: FontWeight.w700,
                      color: change > 0
                          ? EcomsbdColors.goodInk
                          : change < 0
                          ? badInk
                          : EcomsbdColors.ink,
                    ),
                  ),
                  TextSpan(
                    text: context.mv('se.versus', <String, Object?>{
                      'amount': context.taka(before ?? 0),
                    }),
                  ),
                ],
              ),
              style: mvSoft,
            ),
        ],
      ),
      if (split == null)
        StudioNothing(
          context.tr('se.chartNone'),
          hint: context.tr('se.chartNoneHint'),
        )
      else ...<Widget>[
        RunningTotalChart(
          key: ValueKey<String>('chart-$_range'),
          points: series.points,
          label: context.mv('se.chartAria', <String, Object?>{
            'title': title,
            'total': total,
            'campaigns': context.taka(series.totals.campaignPaisa),
            'commission': context.taka(series.totals.commissionPaisa),
          }),
        ),
        _Split(totals: series.totals, split: split),
      ],
    ];
  }
}

DateTime? _dhaka(String? day) =>
    day == null ? null : DateTime.tryParse('${day}T00:00:00+06:00');

class _Split extends StatelessWidget {
  const _Split({required this.totals, required this.split});

  final EarnTotals totals;
  final ({int campaign, int commission}) split;

  @override
  Widget build(BuildContext context) => MvColumn(
    gap: 10,
    children: <Widget>[
      ExcludeSemantics(
        child: ClipRRect(
          borderRadius: BorderRadius.circular(5),
          child: SizedBox(
            height: 10,
            child: Row(
              children: <Widget>[
                if (split.campaign > 0)
                  Expanded(
                    flex: split.campaign,
                    child: const ColoredBox(color: EcomsbdColors.studio),
                  ),
                if (split.campaign > 0 && split.commission > 0)
                  const SizedBox(width: 2),
                if (split.commission > 0)
                  Expanded(
                    flex: split.commission,
                    child: const ColoredBox(color: commissionColor),
                  ),
              ],
            ),
          ),
        ),
      ),
      for (final (key, color, percent, paisa) in <(String, Color, int, int)>[
        (
          'se.campaigns',
          EcomsbdColors.studio,
          split.campaign,
          totals.campaignPaisa,
        ),
        (
          'se.commission',
          commissionColor,
          split.commission,
          totals.commissionPaisa,
        ),
      ])
        Row(
          children: <Widget>[
            Container(
              width: 10,
              height: 10,
              decoration: BoxDecoration(
                color: color,
                borderRadius: BorderRadius.circular(3),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                '${context.tr(key)} ${context.digits('$percent%')}',
                style: mvSoft,
              ),
            ),
            Text(context.taka(paisa), style: mvStrong),
          ],
        ),
    ],
  );
}

/// The line of the running total. A press or a drag along it reads one date; the page still
/// scrolls up and down over it, and the last date read stays (M6).
class RunningTotalChart extends StatefulWidget {
  const RunningTotalChart({
    required this.points,
    required this.label,
    super.key,
  });

  final List<EarnPoint> points;
  final String label;

  @override
  State<RunningTotalChart> createState() => _RunningTotalChartState();
}

class _RunningTotalChartState extends State<RunningTotalChart> {
  int? _at;

  static const double _left = 44;
  static const double _right = 8;

  void _read(double x, double width) {
    final at = nearest(
      (x - _left) / (width - _left - _right),
      widget.points.length,
    );
    if (at != _at) setState(() => _at = at);
  }

  String _day(BuildContext context, EarnPoint point) {
    final from = _dhaka(point.date);
    final to = _dhaka(point.until);
    if (from == null) return '';
    return to == null || point.until == point.date
        ? context.shortDate(from)
        : '${context.shortDate(from)} – ${context.shortDate(to)}';
  }

  String _said(BuildContext context, int i, int total) {
    final point = widget.points[i];
    return <String>[
      '${_day(context, point)}: ${context.taka(total)} ${context.tr('se.soFar')}',
      if (point.campaignPaisa > 0)
        '${context.taka(point.campaignPaisa)} ${context.tr('se.tipCampaigns')}',
      if (point.commissionPaisa > 0)
        '${context.taka(point.commissionPaisa)} '
            '${context.mv('se.tipCommission', <String, Object?>{'n': point.orders})}',
    ].join(' · ');
  }

  @override
  Widget build(BuildContext context) {
    final sums = running(widget.points);
    final n = sums.length;
    if (n == 0) return const SizedBox.shrink();
    final at = (_at ?? n - 1).clamp(0, n - 1);
    String said(int i) => _said(context, i, sums[i]);
    final small = mvSoft.copyWith(fontSize: 12);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        // Two lines are kept for the reading, so the chart does not jump under the finger.
        ConstrainedBox(
          constraints: BoxConstraints(
            minHeight: MediaQuery.textScalerOf(context).scale(42),
          ),
          child: ExcludeSemantics(
            child: Text(
              said(at),
              key: const ValueKey<String>('chart-reading'),
              style: mvSoft.copyWith(color: EcomsbdColors.ink),
            ),
          ),
        ),
        LayoutBuilder(
          builder: (context, box) => Semantics(
            label: widget.label,
            value: said(at),
            increasedValue: at + 1 < n ? said(at + 1) : said(at),
            decreasedValue: at > 0 ? said(at - 1) : said(at),
            onIncrease: () => setState(() => _at = (at + 1).clamp(0, n - 1)),
            onDecrease: () => setState(() => _at = (at - 1).clamp(0, n - 1)),
            child: GestureDetector(
              behavior: HitTestBehavior.opaque,
              onTapDown: (touch) => _read(touch.localPosition.dx, box.maxWidth),
              onHorizontalDragStart: (touch) =>
                  _read(touch.localPosition.dx, box.maxWidth),
              onHorizontalDragUpdate: (touch) =>
                  _read(touch.localPosition.dx, box.maxWidth),
              child: RepaintBoundary(
                child: CustomPaint(
                  size: Size(box.maxWidth, 190),
                  painter: _LinePainter(
                    sums: sums,
                    ticks: scaleOf(sums.last),
                    at: at,
                    axis: (paisa) {
                      final (:n, :unit) = axisNumber(paisa);
                      return unit.isEmpty
                          ? context.digits(n)
                          : context.mv('se.axis.$unit', <String, Object?>{
                              'n': context.digits(n),
                            });
                    },
                    dates: <int, String>{
                      for (final i in labelled(n, 3))
                        i: context.shortDate(
                          _dhaka(widget.points[i].date) ?? DateTime.now(),
                        ),
                    },
                    text: small,
                  ),
                ),
              ),
            ),
          ),
        ),
      ],
    );
  }
}

class _LinePainter extends CustomPainter {
  _LinePainter({
    required this.sums,
    required this.ticks,
    required this.at,
    required this.axis,
    required this.dates,
    required this.text,
  });

  final List<int> sums;
  final List<int> ticks;
  final int at;
  final String Function(int paisa) axis;
  final Map<int, String> dates;
  final TextStyle text;

  @override
  void paint(Canvas canvas, Size size) {
    const left = _RunningTotalChartState._left;
    final box = Rect.fromLTRB(
      left,
      10,
      size.width - _RunningTotalChartState._right,
      size.height - 24,
    );
    final top = ticks.last;
    double x(int i) => sums.length <= 1
        ? box.center.dx
        : box.left + i / (sums.length - 1) * box.width;
    double y(int paisa) => box.bottom - paisa.clamp(0, top) / top * box.height;

    TextPainter word(String value) => TextPainter(
      text: TextSpan(text: value, style: text),
      textDirection: TextDirection.ltr,
    )..layout();

    final grid = Paint()..color = const Color(0xFFE8EAF1);
    for (final tick in ticks) {
      canvas.drawLine(
        Offset(box.left, y(tick)),
        Offset(box.right, y(tick)),
        grid,
      );
      final label = word(axis(tick));
      label.paint(
        canvas,
        Offset(box.left - 6 - label.width, y(tick) - label.height / 2),
      );
      label.dispose();
    }
    for (final entry in dates.entries) {
      final label = word(entry.value);
      final place = (x(entry.key) - label.width / 2).clamp(
        0.0,
        size.width - label.width,
      );
      label.paint(canvas, Offset(place, box.bottom + 6));
      label.dispose();
    }

    final line = Path()..moveTo(x(0), y(sums.first));
    for (var i = 1; i < sums.length; i++) {
      line.lineTo(x(i), y(sums[i]));
    }
    canvas
      ..drawPath(
        Path.from(line)
          ..lineTo(x(sums.length - 1), box.bottom)
          ..lineTo(x(0), box.bottom)
          ..close(),
        Paint()..color = const Color(0x1A6544ED),
      )
      ..drawPath(
        line,
        Paint()
          ..color = EcomsbdColors.studio
          ..style = PaintingStyle.stroke
          ..strokeWidth = 2.5
          ..strokeJoin = StrokeJoin.round
          ..strokeCap = StrokeCap.round,
      );
    final point = Offset(x(at), y(sums[at]));
    canvas
      ..drawLine(
        Offset(point.dx, box.top),
        Offset(point.dx, box.bottom),
        Paint()..color = const Color(0xFFA6ADBB),
      )
      ..drawCircle(point, 7, Paint()..color = Colors.white)
      ..drawCircle(point, 5, Paint()..color = EcomsbdColors.studio);
  }

  @override
  bool shouldRepaint(_LinePainter old) =>
      old.at != at || old.sums != sums || old.text != text;
}
