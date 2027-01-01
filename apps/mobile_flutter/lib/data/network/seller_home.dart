import 'package:dio/dio.dart' show MultipartFile;
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';

typedef NetJson = Map<String, dynamic>;

/// The seller-side calls the network Home and shop profile need.
class SellerNetworkRepository {
  const SellerNetworkRepository(this._api);

  final ApiClient _api;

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

  /// [kind]: `logo` or `cover`.
  Future<NetJson> savePicture(String kind, List<int> photo) => _api.postForm(
    '/market/settings/images/$kind',
    fields: <String, dynamic>{
      'image': MultipartFile.fromBytes(photo, filename: 'photo.jpg'),
    },
  );
}

final sellerNetworkRepositoryProvider = Provider<SellerNetworkRepository>(
  (ref) => SellerNetworkRepository(ref.watch(apiClientProvider)),
);

final shopProfileProvider = FutureProvider.autoDispose<NetJson>(
  (ref) => ref.watch(sellerNetworkRepositoryProvider).shopProfile(),
);
