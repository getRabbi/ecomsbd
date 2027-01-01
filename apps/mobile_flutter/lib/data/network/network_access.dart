import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';

typedef Json = Map<String, dynamic>;

/// WP "Two personas, one key": per-workspace network access (`/v1/network`).
///
/// Browsing is open; acting towards the other side (invite, hire, message,
/// publish, apply, bid) waits for support's approval of the workspace. The
/// API decides; the app shows where the workspace stands.
class NetworkRepository {
  const NetworkRepository(this._api);

  final ApiClient _api;

  Future<Json> access() => _api.get('/network/access');

  Future<Json> request(String? note) => _api.post(
    '/network/access/request',
    body: <String, dynamic>{
      'note': (note?.trim().isEmpty ?? true) ? null : note!.trim(),
    },
  );

  /// Asks for the blue tick, once the list is complete.
  Future<Json> submitVerification() =>
      _api.post('/network/verification/submit');

  Future<List<Json>> brands() async {
    final body = await _api.get('/network/brands');
    return <Json>[
      for (final item in (body['items'] as List<dynamic>? ?? <dynamic>[]))
        item as Json,
    ];
  }

  Future<void> follow(String shopId, {required bool on}) async {
    if (on) {
      await _api.post('/network/brands/$shopId/follow');
    } else {
      await _api.delete('/network/brands/$shopId/follow');
    }
  }
}

final networkRepositoryProvider = Provider<NetworkRepository>(
  (ref) => NetworkRepository(ref.watch(apiClientProvider)),
);

/// `GET /v1/network/access` for the active workspace.
final networkAccessProvider = FutureProvider.autoDispose<Json>(
  (ref) => ref.watch(networkRepositoryProvider).access(),
);

final brandsProvider = FutureProvider.autoDispose<List<Json>>(
  (ref) => ref.watch(networkRepositoryProvider).brands(),
);

/// The checklist support looks at, in order.
const List<String> networkChecklist = <String>[
  'profile_complete',
  'channel_connected',
  'rate_card',
];
