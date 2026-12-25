import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:meta/meta.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';
import '../market/deals.dart';
import '../market/money.dart';
import '../market/trust.dart';

typedef NetJson = Map<String, dynamic>;

/// One "Your jobs today" row on the seller's phone Home (network-first D13:
/// honest only, a row exists only when its count is real and above zero).
enum TodayJob { ship, requests, statement, messages, reviews }

@immutable
class SellerToday {
  const SellerToday({
    this.toShip = 0,
    this.requests = 0,
    this.statementsDue = 0,
    this.unread = 0,
    this.toReview = 0,
  });

  final int toShip;
  final int requests;
  final int statementsDue;
  final int unread;
  final int toReview;

  /// The rows to show, in the order the seller should do them.
  List<(TodayJob, int)> get jobs => <(TodayJob, int)>[
    (TodayJob.ship, toShip),
    (TodayJob.requests, requests),
    (TodayJob.statement, statementsDue),
    (TodayJob.messages, unread),
    (TodayJob.reviews, toReview),
  ].where((row) => row.$2 > 0).toList(growable: false);
}

/// The seller-side calls the network Home and shop profile need.
class SellerNetworkRepository {
  const SellerNetworkRepository(this._api);

  final ApiClient _api;

  /// Creator orders confirmed but not booked with a courier yet: the same
  /// count as the web's "Needs you today".
  Future<int> ordersToShip() async {
    final body = await _api.get(
      '/orders',
      query: <String, dynamic>{
        'via_creator': true,
        'status': 'CONFIRMED',
        'limit': 50,
      },
    );
    final items = body['items'] as List<dynamic>? ?? const <dynamic>[];
    return items
        .whereType<NetJson>()
        .where(
          (order) =>
              (order['fulfillment_state'] as String? ?? 'NOT_BOOKED') ==
              'NOT_BOOKED',
        )
        .length;
  }

  /// `POST /v1/network/invite-link`: the shop's link for creators it knows.
  Future<String> inviteLink() async {
    final body = await _api.post(
      '/network/invite-link',
      body: <String, dynamic>{},
    );
    return body['url'] as String;
  }

  /// The shop profile fields creators see (P5), as the API sends them.
  Future<NetJson> shopProfile() => _api.get('/market/settings');

  Future<NetJson> saveShopProfile(NetJson changes) =>
      _api.patch('/market/settings', body: changes);
}

final sellerNetworkRepositoryProvider = Provider<SellerNetworkRepository>(
  (ref) => SellerNetworkRepository(ref.watch(apiClientProvider)),
);

/// "Your jobs today". Each source is read on its own, so one failing call
/// leaves its row out instead of hiding the whole card.
final sellerTodayProvider = FutureProvider.autoDispose<SellerToday>((
  ref,
) async {
  final network = ref.watch(sellerNetworkRepositoryProvider);
  final deals = ref.watch(dealsRepositoryProvider);
  final money = ref.watch(moneyRepositoryProvider);
  Future<int> safe(Future<int> Function() read) async {
    try {
      return await read();
    } on Object {
      return 0;
    }
  }

  final results = await Future.wait<int>(<Future<int>>[
    safe(network.ordersToShip),
    safe(
      () async =>
          (await deals.requests('applications', state: 'PENDING')).length,
    ),
    safe(
      () async =>
          (await money.statements()).where((s) => canMarkPaid(s.state)).length,
    ),
    safe(
      () async => (await deals.threads()).fold<int>(
        0,
        (sum, thread) => sum + thread.unread,
      ),
    ),
    safe(() => ref.watch(reviewCountProvider.future)),
  ]);
  return SellerToday(
    toShip: results[0],
    requests: results[1],
    statementsDue: results[2],
    unread: results[3],
    toReview: results[4],
  );
});

final shopProfileProvider = FutureProvider.autoDispose<NetJson>(
  (ref) => ref.watch(sellerNetworkRepositoryProvider).shopProfile(),
);
