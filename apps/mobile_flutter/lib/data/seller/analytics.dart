import 'dart:math' as math;

import 'package:flutter/foundation.dart';

import '../market/analytics.dart';
import '../market/earnings_series.dart' show scaleOf;
import '../market/market_v2.dart' show Json, jsonMap, jsonRows;

/// Sales by creators, the rules of the web's `lib/seller-analytics.ts` and
/// `lib/seller-chart.ts`: one metric at a time, per day or as a running total.

const List<int> salesPeriods = <int>[7, 30, 90];
const List<String> salesMetrics = <String>['sales', 'orders', 'commission'];
const List<String> salesViews = <String>['total', 'bars', 'table'];
const List<String> weekdays = <String>[
  'sat',
  'sun',
  'mon',
  'tue',
  'wed',
  'thu',
  'fri',
];
const List<String> daySlots = <String>[
  'morning',
  'midday',
  'afternoon',
  'evening',
  'night',
];

/// The hour before which a post helps, by slot of the day.
const Map<String, int> slotStart = <String, int>{
  'morning': 6,
  'midday': 12,
  'afternoon': 16,
  'evening': 20,
  'night': 0,
};

int _n(Json json, String key) => (json[key] as num?)?.toInt() ?? 0;

@immutable
class SalesDay {
  const SalesDay(
    this.day, {
    this.sales = 0,
    this.orders = 0,
    this.commission = 0,
  });

  factory SalesDay.fromJson(Json json) => SalesDay(
    json['day'] as String? ?? '',
    sales: _n(json, 'sales_paisa'),
    orders: _n(json, 'orders'),
    commission: _n(json, 'commission_paisa'),
  );

  /// `2027-01-01`, a day in Dhaka.
  final String day;
  final int sales;
  final int orders;
  final int commission;

  int of(String metric) => switch (metric) {
    'orders' => orders,
    'commission' => commission,
    _ => sales,
  };

  SalesDay plus(SalesDay other) => SalesDay(
    day,
    sales: sales + other.sales,
    orders: orders + other.orders,
    commission: commission + other.commission,
  );
}

extension SalesReport on AnalyticsReport {
  /// Every day of the period; empty from a server that does not say it yet.
  List<SalesDay> get days => _days('daily');
  List<SalesDay> get daysBefore => _days('daily_before');
  Json get now => jsonMap(json['current']);
  Json get before => jsonMap(json['previous']);

  List<SalesDay> _days(String key) => <SalesDay>[
    for (final row in jsonRows(json[key])) SalesDay.fromJson(row),
  ];
}

int metricOf(Json totals, String metric) =>
    _n(totals, metric == 'orders' ? 'orders' : '${metric}_paisa');

/// A week each at 90 days, from the period's first day; the last one may be short.
List<SalesDay> stepsOf(List<SalesDay> rows, int days) {
  if (days != 90) return rows;
  final out = <SalesDay>[];
  for (final (i, row) in rows.indexed) {
    if (i % 7 == 0) {
      out.add(row);
    } else {
      out.last = out.last.plus(row);
    }
  }
  return out;
}

@immutable
class SalesPoint {
  const SalesPoint(this.day, this.value, {this.before});

  final String day;
  final int value;

  /// The same moment one period earlier; beside a running total only.
  final int? before;
}

List<int> soFar(List<int> values) {
  var sum = 0;
  return <int>[for (final value in values) sum += value];
}

List<SalesPoint> salesPoints(
  AnalyticsReport report,
  int days,
  String metric, {
  required bool total,
}) {
  List<int> of(List<SalesDay> rows) => <int>[
    for (final row in rows) row.of(metric),
  ];
  final now = stepsOf(report.days, days);
  final values = total ? soFar(of(now)) : of(now);
  final before = total
      ? soFar(of(stepsOf(report.daysBefore, days)))
      : const <int>[];
  return <SalesPoint>[
    for (final (i, row) in now.indexed)
      SalesPoint(
        row.day,
        values[i],
        before: i < before.length ? before[i] : null,
      ),
  ];
}

/// How a sum moved against the period before: whole percent, or null when there was
/// nothing.
int? movedPct(int now, int before) =>
    before > 0 ? ((now - before) * 100 / before).round() : null;

/// The share of the widest bar, at least a sliver when there is something.
double barShare(int value, int most) =>
    value > 0 && most > 0 ? math.max(0.02, value / most) : 0;

/// 0 = nothing, 1 to 5 = how full a cell of the week is against its fullest.
int heatOf(int value, int most) =>
    value > 0 && most > 0 ? math.max(1, (value * 5 / most).ceil()) : 0;

/// The steps of the axis: round sums of money, or whole steps of 1, 2 or 5 × 10ⁿ.
List<int> salesScale(int most, {required bool money}) {
  if (money) return scaleOf(most);
  for (var power = 1; ; power *= 10) {
    for (final base in const <int>[1, 2, 5]) {
      final step = base * power;
      final n = math.max(1, (math.max(0, most) / step).ceil());
      if (n <= 4) return <int>[for (var i = 0; i <= n; i++) i * step];
    }
  }
}

/// The lines worth a card, with the creator they are about. The best time stands beside
/// the week itself.
List<({Json insight, AnalyticsCreator? creator})> salesCards(
  AnalyticsReport report,
) => <({Json insight, AnalyticsCreator? creator})>[
  for (final insight in report.insights)
    if (insight['code'] != 'BEST_TIME')
      (
        insight: insight,
        creator: report.creators.where((row) {
          final id = jsonMap(insight['action'])['creator_tenant_id'];
          return id is String
              ? row.id == id
              : row.name.isNotEmpty &&
                    row.name == jsonMap(insight['params'])['creator'];
        }).firstOrNull,
      ),
];
