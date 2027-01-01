import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';
import '../market/market_v2.dart';

/// Orders that a creator brought (seller final, D20): `GET /v1/market/seller-orders`, as the
/// web's `lib/seller-orders.ts`.

const List<String> orderSteps = <String>[
  'confirm',
  'ship',
  'way',
  'delivered',
  'returned',
  'cancelled',
];

int _int(Object? value) => (value as num?)?.toInt() ?? 0;

@immutable
class BroughtOrder {
  const BroughtOrder(this.json);

  final Json json;

  String get id => json['id'] as String;
  String get number => json['order_number'] as String? ?? '';
  DateTime? get madeAt => DateTime.tryParse('${json['created_at'] ?? ''}');
  String get step => json['step'] as String? ?? 'way';
  String? get customerId => json['customer_id'] as String?;
  String? get buyer => json['buyer'] as String?;

  /// The API masks the number; the full one is asked for when the shop calls.
  String get phone => json['phone_masked'] as String? ?? '';
  String get product => json['product'] as String? ?? '';
  int get quantity => _int(json['quantity'] ?? 1);

  /// Other products in the same order.
  int get more => _int(json['more']);
  String? get photo => json['image_url'] as String?;
  int get pricePaisa => _int(json['price_paisa']);
  int get codPaisa => _int(json['cod_paisa']);
  Json get creator => json['creator'] as Json? ?? const <String, dynamic>{};

  /// The first name of who brought it, else their handle.
  String get by {
    final name = '${creator['name'] ?? ''}'.trim();
    return name.isEmpty
        ? '@${creator['handle'] ?? ''}'
        : name.split(RegExp(r'\s+')).first;
  }

  /// 0 once it came back or was cancelled; `null` before there is one.
  int? get commissionPaisa =>
      json['commission_paisa'] == null ? null : _int(json['commission_paisa']);
  String? get courier => json['courier'] as String?;
  String? get tracking => json['tracking_code'] as String?;

  /// A parcel the shop took itself: it says by hand how that ended.
  bool get byHand => step == 'way' && courier == 'manual';

  String get place => <String>{
    for (final key in const <String>['area', 'district'])
      if ('${json[key] ?? ''}'.isNotEmpty) '${json[key]}',
  }.join(', ');
}

@immutable
class BroughtOrders {
  const BroughtOrders({
    required this.items,
    required this.counts,
    required this.any,
    this.next,
  });

  factory BroughtOrders.fromJson(Json json) {
    final counts = json['counts'] as Json? ?? const <String, dynamic>{};
    return BroughtOrders(
      items: <BroughtOrder>[
        for (final row in jsonRows(json['items'])) BroughtOrder(row),
      ],
      counts: <String, int>{
        for (final step in orderSteps)
          step: _int((counts[step] as Json?)?['count']),
      },
      any: jsonRows(json['creators']).isNotEmpty,
      next: json['next_cursor'] as String?,
    );
  }

  final List<BroughtOrder> items;
  final Map<String, int> counts;

  /// A creator has brought an order at some time, maybe not in these days.
  final bool any;
  final String? next;

  int get all => counts.values.fold(0, (sum, n) => sum + n);
}

typedef OrdersAsked = ({String? step, String range, String text});

class SellerOrdersRepository {
  const SellerOrdersRepository(this._api);

  final ApiClient _api;

  Future<BroughtOrders> list(OrdersAsked asked, {String? cursor}) async =>
      BroughtOrders.fromJson(
        await _api.get(
          '/market/seller-orders',
          query: <String, dynamic>{
            'range': asked.range,
            'status': ?asked.step,
            if (asked.text.isNotEmpty) 'q': asked.text,
            'limit': 25,
            'cursor': ?cursor,
          },
        ),
      );

  Future<BroughtOrder?> one(String id) async => BroughtOrders.fromJson(
    await _api.get(
      '/market/seller-orders',
      query: <String, dynamic>{'order': id, 'range': 'all', 'limit': 1},
    ),
  ).items.where((order) => order.id == id).firstOrNull;

  Future<void> say(String id, String status, {String? reason}) => _api.patch(
    '/orders/$id',
    body: <String, dynamic>{'status': status, 'cancellation_reason': ?reason},
  );

  Future<void> sendByHand(String id, String tracking) => _api.post(
    '/consignments/orders/$id/dispatch',
    body: <String, dynamic>{
      'provider': 'manual',
      if (tracking.isNotEmpty) 'tracking_code': tracking,
    },
  );

  /// How a parcel that the shop took itself ended.
  Future<void> finish(String id, String status) async {
    final parcel = (await _api.get('/orders/$id'))['consignment_id'];
    await _api.post(
      '/consignments/$parcel/outcome',
      body: <String, dynamic>{'status': status},
    );
  }
}

final sellerOrdersRepositoryProvider = Provider<SellerOrdersRepository>(
  (ref) => SellerOrdersRepository(ref.watch(apiClientProvider)),
);

final broughtOrdersProvider = FutureProvider.autoDispose
    .family<BroughtOrders, OrdersAsked>(
      (ref, asked) => ref.watch(sellerOrdersRepositoryProvider).list(asked),
    );
