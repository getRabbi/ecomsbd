import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:in_app_purchase/in_app_purchase.dart';

/// A pack purchase as Google Play reports it.
@immutable
class PlayPurchase {
  const PlayPurchase({
    required this.productId,
    required this.token,
    required this.state,
  });

  final String productId;

  /// What the server asks Google about.
  final String token;
  final PlayPurchaseState state;
}

enum PlayPurchaseState { paid, pending, failed }

/// Google Play, for SMS and call packs (fees program P6).
///
/// The app only starts a purchase and hands its token to the server. It never consumes
/// or acknowledges one: the server does that after it has added the credit. Until then
/// Google keeps the purchase, so [resend] brings it back and it is sent again, which adds
/// nothing twice.
abstract class PackStore {
  Stream<PlayPurchase> get purchases;

  /// False when Google Play has no such product or is not there.
  Future<bool> buy(String productId);

  /// Every purchase Google still holds comes back on [purchases].
  Future<void> resend();
}

class GooglePackStore implements PackStore {
  const GooglePackStore();

  InAppPurchase get _play => InAppPurchase.instance;

  bool get _android =>
      !kIsWeb && defaultTargetPlatform == TargetPlatform.android;

  @override
  Stream<PlayPurchase> get purchases => !_android
      ? const Stream<PlayPurchase>.empty()
      : _play.purchaseStream.expand(
          (rows) => <PlayPurchase>[
            for (final row in rows)
              PlayPurchase(
                productId: row.productID,
                token: row.verificationData.serverVerificationData,
                state: switch (row.status) {
                  PurchaseStatus.purchased ||
                  PurchaseStatus.restored => PlayPurchaseState.paid,
                  PurchaseStatus.pending => PlayPurchaseState.pending,
                  PurchaseStatus.error ||
                  PurchaseStatus.canceled => PlayPurchaseState.failed,
                },
              ),
          ],
        );

  @override
  Future<bool> buy(String productId) async {
    if (!_android || !await _play.isAvailable()) return false;
    final found = await _play.queryProductDetails(<String>{productId});
    if (found.productDetails.isEmpty) return false;
    return _play.buyConsumable(
      purchaseParam: PurchaseParam(productDetails: found.productDetails.first),
      // The server consumes it, after the credit is in.
      autoConsume: false,
    );
  }

  @override
  Future<void> resend() async {
    if (_android && await _play.isAvailable()) await _play.restorePurchases();
  }
}

final packStoreProvider = Provider<PackStore>((ref) => const GooglePackStore());
