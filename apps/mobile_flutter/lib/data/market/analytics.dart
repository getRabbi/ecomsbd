import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';

/// Seller Analytics and the seller's Creators feed on the phone (Analytics + Matching
/// A-4; mirrors `backend/app/api/v1/market_analytics.py` and
/// `backend/app/api/v1/discovery_seller.py`). The API counts; the phone words and
/// draws. A value the API leaves out is not shown, never replaced.

Map<String, dynamic> _map(Object? value) =>
    value is Map<String, dynamic> ? value : const <String, dynamic>{};

List<Map<String, dynamic>> _list(Object? value) => <Map<String, dynamic>>[
  for (final row in (value as List<dynamic>? ?? const <dynamic>[]))
    if (row is Map<String, dynamic>) row,
];

int _int(Object? value) => (value as num?)?.toInt() ?? 0;
int? _intOrNull(Object? value) => (value as num?)?.toInt();

const List<int> analyticsPeriods = <int>[7, 30, 90];

/// Saturday first, Asia/Dhaka (A11); the 5 slots in the API's order.
const List<String> analyticsWeekdays = <String>[
  'sat',
  'sun',
  'mon',
  'tue',
  'wed',
  'thu',
  'fri',
];
const List<String> analyticsSlots = <String>[
  'morning',
  'midday',
  'afternoon',
  'evening',
  'night',
];

@immutable
class AnalyticsTotals {
  const AnalyticsTotals(this.json);

  final Map<String, dynamic> json;

  int get orders => _int(json['orders']);
  int get delivered => _int(json['delivered']);
  int get returned => _int(json['returned']);
  int get onWay => _int(json['on_way']);
  int? get rateBps => _intOrNull(json['delivery_rate_bps']);
  int get salesPaisa => _int(json['sales_paisa']);
  int get commissionPaisa => _int(json['commission_paisa']);
  int get commissionPaidPaisa => _int(json['commission_paid_paisa']);
  int get commissionDuePaisa => _int(json['commission_due_paisa']);
  int? get backX100 => _intOrNull(json['back_per_taka_x100']);
  int? get costPerDeliveredPaisa =>
      _intOrNull(json['cost_per_delivered_paisa']);
}

@immutable
class AnalyticsCreator extends AnalyticsTotals {
  const AnalyticsCreator(super.json);

  String get id => json['creator_tenant_id'] as String? ?? '';
  String get name => json['name'] as String? ?? '';
  String get platform => json['platform'] as String? ?? 'OTHER';
  String? get code => json['code'] as String?;
  int get posts => _int(json['posts']);
  int get clicks => _int(json['clicks']);
  String get chip => json['chip'] as String? ?? 'TOO_EARLY';
}

@immutable
class AnalyticsReport {
  const AnalyticsReport(this.json);

  factory AnalyticsReport.fromJson(Map<String, dynamic> json) =>
      AnalyticsReport(json);

  final Map<String, dynamic> json;

  bool get empty => json['empty'] as bool? ?? false;
  String get firstDay => json['first_day'] as String? ?? '';
  String get lastDay => json['last_day'] as String? ?? '';
  AnalyticsTotals get current => AnalyticsTotals(_map(json['current']));
  Map<String, dynamic> change(String key) => _map(_map(json['changes'])[key]);
  int? get otherOrdersRateBps => _intOrNull(json['other_orders_rate_bps']);
  List<Map<String, dynamic>> get series => _list(json['series']);
  Map<String, dynamic> get funnel => _map(json['funnel']);
  List<AnalyticsCreator> get creators => <AnalyticsCreator>[
    for (final row in _list(json['creators'])) AnalyticsCreator(row),
  ];
  List<Map<String, dynamic>> split(String tab) =>
      _list(_map(json['splits'])[tab]);
  Map<String, dynamic>? get districtNote {
    final note = _map(json['splits'])['district_note'];
    return note is Map<String, dynamic> ? note : null;
  }

  List<List<int>> get heatCells => <List<int>>[
    for (final row
        in (_map(json['heatmap'])['cells'] as List<dynamic>? ??
            const <dynamic>[]))
      <int>[for (final n in row as List<dynamic>) _int(n)],
  ];
  Map<String, dynamic>? get heatBest {
    final best = _map(json['heatmap'])['best'];
    return best is Map<String, dynamic> ? best : null;
  }

  List<Map<String, dynamic>> get insights => _list(json['insights']);
}

@immutable
class CreatorPanelData {
  const CreatorPanelData(this.json);

  final Map<String, dynamic> json;

  List<Map<String, dynamic>> get daily => _list(json['daily']);
  Map<String, dynamic>? get story {
    final story = json['story'];
    return story is Map<String, dynamic> ? story : null;
  }

  List<Map<String, dynamic>> get districts => _list(json['districts']);
  List<Map<String, dynamic>> get methods => _list(json['methods']);
}

// ------------------------------------------------------------ seller feed ---

const List<String> sellerFeedSurfaces = <String>[
  'for_you',
  'following',
  'new',
  'saved',
];

const List<String> sellerHideReasons = <String>[
  'NOT_MY_PRODUCT',
  'TOO_SMALL',
  'FAR_FROM_MY_BUYERS',
  'ALREADY_WORK_WITH',
];

@immutable
class SellerFeedItem {
  const SellerFeedItem(this.json);

  final Map<String, dynamic> json;

  String get kind => json['kind'] as String? ?? 'BEST_MATCH';
  int get position => _int(json['position']);
  Map<String, dynamic> get creator => _map(json['creator']);
  String get creatorId => creator['creator_tenant_id'] as String? ?? '';
  String get name => creator['name'] as String? ?? '';
  String get handle => creator['handle'] as String? ?? '';
  int get level => _int(creator['level']);
  List<String> get niches => <String>[
    for (final n in (creator['niches'] as List<dynamic>? ?? const <dynamic>[]))
      '$n',
  ];
  String? get inviteListingId => json['invite_listing_id'] as String?;
  Map<String, dynamic> get params => _map(json['params']);
  List<Map<String, dynamic>> get why => _list(json['why']);
  bool get explore => json['explore'] as bool? ?? false;
  bool get saved => json['saved'] as bool? ?? false;
  bool get following => json['following'] as bool? ?? false;
}

@immutable
class SellerFeedPage {
  const SellerFeedPage(this.json);

  final Map<String, dynamic> json;

  String get requestId => json['request_id'] as String? ?? '';
  String get eventSurface => json['event_surface'] as String? ?? 'other';
  String? get nextCursor => json['next_cursor'] as String?;
  bool get hasListing => json['has_listing'] as bool? ?? false;
  int get followers => _int(json['followers']);
  Map<String, dynamic>? get completeness {
    final c = json['completeness'];
    return c is Map<String, dynamic> ? c : null;
  }

  List<SellerFeedItem> get items => <SellerFeedItem>[
    for (final row in _list(json['items'])) SellerFeedItem(row),
  ];
}

/// M4: one reason in plain words, from its code and real params.
String reasonText(
  Map<String, dynamic> reason,
  String Function(String, [Map<String, Object?>?]) tr,
) {
  final p = _map(reason['params']);
  switch (reason['code']) {
    case 'POST_SOLD':
      return tr('sf.why.POST_SOLD', <String, Object?>{
        'delivered': _int(p['delivered']),
        'days': _int(p['days']),
        'platform': tr('an.pf.${p['platform'] ?? 'OTHER'}'),
      });
    case 'NICHE_MATCH':
      return tr('sf.why.NICHE_MATCH', <String, Object?>{
        'category': '${p['category'] ?? ''}'.replaceAll('-', ' '),
      });
    case 'MATCH':
      return tr('sf.why.MATCH', <String, Object?>{'pct': _int(p['pct'])});
    case 'DISTRICTS':
      return tr('sf.why.DISTRICTS', <String, Object?>{
        'districts': (p['districts'] as List<dynamic>? ?? const <dynamic>[])
            .join(', '),
      });
    case 'DELIVERED_TOP':
      return tr('sf.why.DELIVERED_TOP', <String, Object?>{
        'pct': _int(p['top_pct']),
      });
    case 'LIKE':
      return tr('sf.why.LIKE', <String, Object?>{'name': p['name'] ?? ''});
    case 'YOU_FOLLOW':
    case 'FOLLOWS_YOU':
    case 'NEW':
      return tr('sf.why.${reason['code']}');
    default:
      return '';
  }
}

/// The card's headline by kind (real params only).
String kindLine(
  SellerFeedItem item,
  String Function(String, [Map<String, Object?>?]) tr,
) {
  final p = item.params;
  switch (item.kind) {
    case 'POST_SOLD':
      return tr('sf.kind.POST_SOLD', <String, Object?>{
        'delivered': _int(p['delivered']),
        'days': _int(p['days']),
      });
    case 'LOOKALIKE':
      return tr('sf.kind.LOOKALIKE', <String, Object?>{
        'name': p['like'] ?? '',
      });
    case 'FOLLOWING':
      return tr('sf.kind.FOLLOWING', <String, Object?>{
        'posts': _int(p['posts']),
        'deals': _int(p['deals']),
      });
    case 'NEW':
      return tr('sf.kind.NEW');
    default:
      return tr('sf.kind.BEST_MATCH');
  }
}

// ------------------------------------------------------------- repository ---

class AnalyticsRepository {
  const AnalyticsRepository(this._api);

  final ApiClient _api;

  Future<AnalyticsReport> report(int days, {String? listingId}) async =>
      AnalyticsReport.fromJson(
        await _api.get(
          '/market/seller/analytics',
          query: <String, dynamic>{'days': days, 'listing_id': ?listingId},
        ),
      );

  Future<CreatorPanelData> creator(String creatorId, int days) async =>
      CreatorPanelData(
        await _api.get(
          '/market/seller/analytics/creators/$creatorId',
          query: <String, dynamic>{'days': days},
        ),
      );

  Future<SellerFeedPage> sellerFeed(String surface, {String? cursor}) async =>
      SellerFeedPage(
        await _api.get(
          '/discovery/seller/feed',
          query: <String, dynamic>{'surface': surface, 'cursor': ?cursor},
        ),
      );

  Future<void> sellerEvents(List<Map<String, dynamic>> events) async {
    if (events.isEmpty) return;
    await _api.post(
      '/discovery/seller/events',
      body: <String, dynamic>{'events': events},
    );
  }

  Future<Map<String, dynamic>> sellerAction(
    String action,
    String creatorId, {
    String? listingId,
    String? reason,
    String? surface,
    String? requestId,
    int? position,
  }) => _api.post(
    '/discovery/seller/actions',
    body: <String, dynamic>{
      'action': action,
      'creator_tenant_id': creatorId,
      'listing_id': ?listingId,
      'reason': ?reason,
      'surface': ?surface,
      'request_id': ?requestId,
      'position': ?position,
    },
  );

  /// M6: Undo of the creator's "Not for me".
  Future<void> unhideDeal(String listingId) async {
    await _api.delete('/market/listings/$listingId/hide');
  }

  /// M2: the "Early access" paid-work card records interest only.
  Future<void> paidInterest() async {
    await _api.post(
      '/market/paid-work/interest',
      body: <String, dynamic>{'surface': 'paid_work'},
    );
  }
}

final analyticsRepositoryProvider = Provider<AnalyticsRepository>((ref) {
  return AnalyticsRepository(ref.watch(apiClientProvider));
});

final analyticsReportProvider = FutureProvider.autoDispose
    .family<AnalyticsReport, (int, String?)>((ref, key) {
      return ref
          .watch(analyticsRepositoryProvider)
          .report(key.$1, listingId: key.$2);
    });

final creatorPanelProvider = FutureProvider.autoDispose
    .family<CreatorPanelData, (String, int)>((ref, key) {
      return ref.watch(analyticsRepositoryProvider).creator(key.$1, key.$2);
    });
