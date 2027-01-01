import 'package:flutter/material.dart';

import '../../data/market/earnings_series.dart'
    show axisNumber, labelled, nearest;
import '../../data/seller/analytics.dart';
import '../market_v2/mv_ui.dart';
import 'seller_ui.dart';

/// The shop's chart: one metric in the brand's colour, the period before as a dashed grey
/// line. A press or a drag along it reads one day; the page still scrolls up and down over
/// it, and the last day read stays (M6).
class SalesChart extends StatefulWidget {
  const SalesChart({
    required this.points,
    required this.label,
    required this.name,
    required this.say,
    this.short,
    this.money = true,
    this.bars = false,
    super.key,
  });

  final List<SalesPoint> points;

  /// What the whole chart shows, for a reader who cannot see it.
  final String label;

  /// A day in words, and the short one under the chart.
  final String Function(String day) name;
  final String Function(String day)? short;
  final String Function(int value) say;
  final bool money;
  final bool bars;

  @override
  State<SalesChart> createState() => _SalesChartState();
}

class _SalesChartState extends State<SalesChart> {
  int? _at;

  static const double _left = 44;
  static const double _right = 8;

  void _read(double x, double width) {
    final n = widget.points.length;
    final share = (x - _left) / (width - _left - _right);
    // A bar has a width of its own; a point of the line is a place.
    final at = widget.bars
        ? (share * n).floor().clamp(0, n - 1)
        : nearest(share, n);
    if (at != _at) setState(() => _at = at);
  }

  String _said(int i) {
    final point = widget.points[i];
    final before = point.before;
    return '${widget.name(point.day)}: ${widget.say(point.value)}'
        '${before == null ? '' : ', ${context.mv('s.an.before')}: ${widget.say(before)}'}';
  }

  @override
  Widget build(BuildContext context) {
    final points = widget.points;
    final n = points.length;
    if (n == 0) return const SizedBox.shrink();
    final at = (_at ?? n - 1).clamp(0, n - 1);
    final most = points.fold(
      0,
      (top, point) => <int>[
        top,
        point.value,
        point.before ?? 0,
      ].reduce((a, b) => a > b ? a : b),
    );
    final short = widget.short ?? widget.name;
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
              _said(at),
              key: const ValueKey<String>('chart-reading'),
              style: slHint.copyWith(color: slInk),
            ),
          ),
        ),
        LayoutBuilder(
          builder: (context, box) => Semantics(
            label: widget.label,
            value: _said(at),
            increasedValue: _said((at + 1).clamp(0, n - 1)),
            decreasedValue: _said((at - 1).clamp(0, n - 1)),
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
                  size: Size(box.maxWidth, 180),
                  painter: _SalesPainter(
                    points: points,
                    bars: widget.bars,
                    ticks: salesScale(most, money: widget.money),
                    at: at,
                    axis: (value) {
                      if (!widget.money) return context.digits(value);
                      final (:n, :unit) = axisNumber(value);
                      return unit.isEmpty
                          ? context.digits(n)
                          : context.mv('se.axis.$unit', <String, Object?>{
                              'n': context.digits(n),
                            });
                    },
                    dates: <int, String>{
                      for (final i in labelled(n, 3)) i: short(points[i].day),
                    },
                    text: slHint.copyWith(fontSize: 12),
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

class _SalesPainter extends CustomPainter {
  _SalesPainter({
    required this.points,
    required this.bars,
    required this.ticks,
    required this.at,
    required this.axis,
    required this.dates,
    required this.text,
  });

  final List<SalesPoint> points;
  final bool bars;
  final List<int> ticks;
  final int at;
  final String Function(int value) axis;
  final Map<int, String> dates;
  final TextStyle text;

  static const Color _before = Color(0xFF8A91A1);

  @override
  void paint(Canvas canvas, Size size) {
    final n = points.length;
    final box = Rect.fromLTRB(
      _SalesChartState._left,
      10,
      size.width - _SalesChartState._right,
      size.height - 24,
    );
    final top = ticks.last;
    final slot = box.width / n;
    double x(int i) => bars
        ? box.left + (i + 0.5) * slot
        : n == 1
        ? box.center.dx
        : box.left + i / (n - 1) * box.width;
    double y(int value) => box.bottom - value.clamp(0, top) / top * box.height;

    TextPainter word(String value) => TextPainter(
      text: TextSpan(text: value, style: text),
      textDirection: TextDirection.ltr,
    )..layout();

    final grid = Paint()..color = slLine;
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
    for (final MapEntry(key: i, value: name) in dates.entries) {
      final label = word(name);
      label.paint(
        canvas,
        Offset(
          (x(i) - label.width / 2).clamp(0.0, size.width - label.width),
          box.bottom + 6,
        ),
      );
      label.dispose();
    }

    if (bars) {
      final wide = (slot - 2).clamp(2.0, 26.0);
      for (final (i, point) in points.indexed) {
        if (point.value <= 0) continue;
        final height = (box.bottom - y(point.value)).clamp(2.0, box.height);
        canvas.drawRRect(
          RRect.fromRectAndCorners(
            Rect.fromLTWH(x(i) - wide / 2, box.bottom - height, wide, height),
            topLeft: const Radius.circular(4),
            topRight: const Radius.circular(4),
          ),
          Paint()..color = i == at ? slBrandInk : slMain,
        );
      }
      return;
    }

    Path line(int? Function(SalesPoint point) value) {
      final path = Path();
      var begun = false;
      for (final (i, point) in points.indexed) {
        final at = value(point);
        if (at == null) continue;
        begun ? path.lineTo(x(i), y(at)) : path.moveTo(x(i), y(at));
        begun = true;
      }
      return path;
    }

    final pen = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2
      ..strokeJoin = StrokeJoin.round
      ..strokeCap = StrokeCap.round;
    for (final metric in line((point) => point.before).computeMetrics()) {
      for (var from = 0.0; from < metric.length; from += 9) {
        canvas.drawPath(
          metric.extractPath(from, from + 4),
          pen..color = _before,
        );
      }
    }
    canvas.drawPath(
      line((point) => point.value),
      pen
        ..color = slMain
        ..strokeWidth = 2.5,
    );
    final here = Offset(x(at), y(points[at].value));
    canvas
      ..drawLine(
        Offset(here.dx, box.top),
        Offset(here.dx, box.bottom),
        Paint()..color = const Color(0xFFA6ADBB),
      )
      ..drawCircle(here, 7, Paint()..color = Colors.white)
      ..drawCircle(here, 5, Paint()..color = slMain);
  }

  @override
  bool shouldRepaint(_SalesPainter old) =>
      old.at != at ||
      old.points != points ||
      old.bars != bars ||
      old.text != text;
}
