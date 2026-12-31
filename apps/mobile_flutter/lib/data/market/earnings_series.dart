import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_error.dart';
import 'withdraw.dart' show dayKey;

/// What was earned over time and through which link (`/market/earnings/series` and
/// `/links`), with the chart's arithmetic. The same rules as `apps/web/lib/earnings-chart.ts`.

int _int(Object? raw) => (raw as num?)?.toInt() ?? 0;
Map<String, dynamic> _map(Object? raw) =>
    raw is Map<String, dynamic> ? raw : const <String, dynamic>{};
List<Map<String, dynamic>> _rows(Object? raw) => <Map<String, dynamic>>[
  for (final row in raw is List ? raw : const <dynamic>[])
    if (row is Map<String, dynamic>) row,
];

const List<String> earnRanges = <String>['7', '30', '90', 'all'];

@immutable
class EarnTotals {
  const EarnTotals({
    this.campaignPaisa = 0,
    this.commissionPaisa = 0,
    this.orders = 0,
  });

  factory EarnTotals.fromJson(Map<String, dynamic> json) => EarnTotals(
    campaignPaisa: _int(json['campaign_paisa']),
    commissionPaisa: _int(json['commission_paisa']),
    orders: _int(json['orders']),
  );

  final int campaignPaisa;
  final int commissionPaisa;
  final int orders;

  int get totalPaisa => campaignPaisa + commissionPaisa;
}

/// One day, week or month; [until] is its last day.
@immutable
class EarnPoint extends EarnTotals {
  const EarnPoint({
    required this.date,
    required this.until,
    super.campaignPaisa,
    super.commissionPaisa,
    super.orders,
  });

  factory EarnPoint.fromJson(Map<String, dynamic> json) => EarnPoint(
    date: json['date'] as String? ?? '',
    until: (json['until'] ?? json['date']) as String? ?? '',
    campaignPaisa: _int(json['campaign_paisa']),
    commissionPaisa: _int(json['commission_paisa']),
    orders: _int(json['orders']),
  );

  final String date;
  final String until;
}

@immutable
class EarningsSeries {
  const EarningsSeries({
    required this.points,
    required this.totals,
    this.from,
    this.beforePaisa,
  });

  factory EarningsSeries.fromJson(Map<String, dynamic> json) => EarningsSeries(
    points: <EarnPoint>[
      for (final row in _rows(json['points'])) EarnPoint.fromJson(row),
    ],
    totals: EarnTotals.fromJson(_map(json['totals'])),
    from: json['from'] as String?,
    beforePaisa: json['previous'] is Map<String, dynamic>
        ? EarnTotals.fromJson(_map(_map(json['previous'])['totals'])).totalPaisa
        : null,
  );

  final List<EarnPoint> points;
  final EarnTotals totals;
  final String? from;

  /// What the period before brought; `null` when there is none.
  final int? beforePaisa;

  /// Percent against the period before; `null` when there is nothing to compare with.
  int? get change {
    final before = beforePaisa ?? 0;
    return before > 0
        ? ((totals.totalPaisa - before) / before * 100).round()
        : null;
  }
}

/// The total so far at each point.
List<int> running(List<EarnTotals> points) {
  var sum = 0;
  return <int>[for (final point in points) sum += point.totalPaisa];
}

/// Round steps of 1, 2, 2.5 or 5 × 10ⁿ taka, at most four of them above zero; in paisa.
List<int> scaleOf(int maxPaisa) {
  final max = math.max(0, maxPaisa) / 100;
  if (max == 0) return const <int>[0, 50000, 100000];
  for (var power = 10; ; power *= 10) {
    for (final base in const <double>[1, 2, 2.5, 5]) {
      final step = base * power;
      final n = math.max(1, (max / step - 1e-9).ceil());
      if (n <= 4) {
        return <int>[for (var i = 0; i <= n; i++) (i * step * 100).round()];
      }
    }
  }
}

/// 2500 → "2,500"; from ten thousand in K, from a lakh in L (`se.axis.*` has the words).
({String n, String unit}) axisNumber(int paisa) {
  final taka = (paisa / 100).round();
  String short(double value) =>
      value.toStringAsFixed(2).replaceFirst(RegExp(r'\.?0+$'), '');
  if (taka >= 100000) return (n: short(taka / 100000), unit: 'l');
  if (taka >= 10000) return (n: short(taka / 1000), unit: 'k');
  return (
    n: '$taka'.replaceAllMapped(
      RegExp(r'(\d)(?=(\d{3})+$)'),
      (m) => '${m[1]},',
    ),
    unit: '',
  );
}

/// The point nearest to a place on the chart, as a share of its width.
int nearest(double share, int n) =>
    n <= 1 ? 0 : (share * (n - 1)).round().clamp(0, n - 1);

/// Which points get a date: the first and the last, and at most [most] in all.
List<int> labelled(int n, int most) {
  if (n <= 0) return const <int>[];
  if (n <= most) return <int>[for (var i = 0; i < n; i++) i];
  final gaps = math.max(1, most - 1);
  return <int>{
    for (var i = 0; i <= gaps; i++) (i * (n - 1) / gaps).round(),
  }.toList();
}

/// Campaigns and commission as whole percents that make 100; `null` without money.
({int campaign, int commission})? splitOf(EarnTotals totals) {
  final a = math.max(0, totals.campaignPaisa);
  final b = math.max(0, totals.commissionPaisa);
  if (a + b == 0) return null;
  // Neither side disappears while it has money.
  final campaign = a == 0
      ? 0
      : b == 0
      ? 100
      : (a / (a + b) * 100).round().clamp(1, 99);
  return (campaign: campaign, commission: 100 - campaign);
}

/// "5.1%": one decimal under ten; `null` without a base.
String? shareText(int part, int? whole) {
  if (whole == null || whole == 0) return null;
  final share = part / whole * 100;
  final text = share < 10
      ? '${(share * 10).round() / 10}'.replaceFirst(RegExp(r'\.0$'), '')
      : '${share.round()}';
  return '$text%';
}

/// What becomes available next, one line per Dhaka day.
List<({DateTime at, int paisa, int count})> releaseDays(
  List<(DateTime, int)> rows,
) {
  final sorted = <(DateTime, int)>[...rows]
    ..sort((a, b) => a.$1.compareTo(b.$1));
  final days = <String, ({DateTime at, int paisa, int count})>{};
  for (final (at, paisa) in sorted) {
    final seen = days[dayKey(at)];
    days[dayKey(at)] = (
      at: seen?.at ?? at,
      paisa: (seen?.paisa ?? 0) + paisa,
      count: (seen?.count ?? 0) + 1,
    );
  }
  return days.values.toList();
}

/// One link, or one code, and what it brought.
@immutable
class LinkRow {
  const LinkRow(this.json);

  final Map<String, dynamic> json;

  String get id => '${json['contract_id']}';
  String get shop => json['seller_name'] as String? ?? '';
  String? get code => json['code'] as String?;
  String? get imageUrl => json['image_url'] as String?;

  /// The address to copy; `null` when the link is closed.
  String? get link =>
      json['path'] is String ? 'https://ecomsbd.com${json['path']}' : null;

  /// `null`: clicks are not counted this far back.
  int? get clicks => (json['clicks'] as num?)?.toInt();
  int get orders => _int(json['orders']);
  int get delivered => _int(json['delivered']);
  int get earnedPaisa => _int(json['earned_paisa']);

  String title({required bool bangla}) =>
      ((bangla ? json['title_bn'] : json['title_en']) ??
              json['title_en'] ??
              json['title_bn'] ??
              shop)
          as String;
}

@immutable
class LinksView {
  const LinksView({required this.items, required this.totals});

  factory LinksView.fromJson(Map<String, dynamic> json) => LinksView(
    items: <LinkRow>[for (final row in _rows(json['items'])) LinkRow(row)],
    totals: _map(json['totals']),
  );

  final List<LinkRow> items;
  final Map<String, dynamic> totals;

  int? get clicks => (totals['clicks'] as num?)?.toInt();
  int get orders => _int(totals['orders']);
  int get delivered => _int(totals['delivered']);
  int get returned => _int(totals['returned']);
  int get onTheWay => _int(totals['on_the_way']);
}

/// `null`: this server does not know the question yet (an app newer than its server).
Future<T?> _orNull<T>(Future<T> Function() read) async {
  try {
    return await read();
  } on ApiError catch (error) {
    if (error.statusCode == 404) return null;
    rethrow;
  }
}

final earningsSeriesProvider = FutureProvider.autoDispose
    .family<EarningsSeries?, String>((ref, range) {
      final api = ref.watch(apiClientProvider);
      return _orNull(
        () async => EarningsSeries.fromJson(
          await api.get(
            '/market/earnings/series',
            query: <String, dynamic>{'range': range},
          ),
        ),
      );
    });

final earningsLinksProvider = FutureProvider.autoDispose<LinksView?>((ref) {
  final api = ref.watch(apiClientProvider);
  return _orNull(
    () async => LinksView.fromJson(
      await api.get(
        '/market/earnings/links',
        query: <String, dynamic>{'range': 'all'},
      ),
    ),
  );
});
