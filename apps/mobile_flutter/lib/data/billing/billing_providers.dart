import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../account/account_repository.dart';
import '../account/models.dart';
import '../commerce/commerce_providers.dart';
import 'billing_repository.dart';
import 'manual_payment.dart';
import 'models.dart';
import 'plans.dart';

/// Wiring for billing, account and privacy.
///
/// None of these are cached on the device. A cached price or credit is wrong money,
/// and a stale device list is a security answer that is wrong.

final billingRepositoryProvider = Provider<BillingRepository>((ref) {
  return BillingRepository(ref.watch(apiClientProvider));
});

final accountRepositoryProvider = Provider<AccountRepository>((ref) {
  return AccountRepository(ref.watch(apiClientProvider));
});

/// Who may buy packs, use codes and prove the shop's phone (`billing.manage`), as in the API.
final canManageBillingProvider = Provider<bool>(
  (ref) =>
      ref.watch(authControllerProvider).profile?.can('billing.manage') ?? false,
);

/// The offers this shop has, for the Workstation page and the banner.
final myOffersProvider = FutureProvider.autoDispose<MyOffers>((ref) {
  ref.watch(tenantIdProvider);
  return ref.watch(billingRepositoryProvider).offers();
});

/// What a deal of this type and amount costs the shop now.
final dealQuoteProvider = FutureProvider.autoDispose
    .family<DealQuote, ({String type, int amount})>((ref, ask) {
      return ref.watch(billingRepositoryProvider).quote(ask.type, ask.amount);
    });

final publicPricingProvider = FutureProvider.autoDispose<PublicPricing?>(
  (ref) => ref.watch(billingRepositoryProvider).pricing(),
);

/// SMS and call credit, and the packs on sale.
final packShelfProvider = FutureProvider.autoDispose<PackShelf>((ref) {
  ref.watch(tenantIdProvider);
  return ref.watch(billingRepositoryProvider).packs();
});

/// Plans (Q3): never cached, like every price here.
final planOptionsProvider = FutureProvider.autoDispose<PlanOptions>((ref) {
  ref.watch(tenantIdProvider);
  return ref.watch(billingRepositoryProvider).planOptions();
});

final creditsProvider = FutureProvider.autoDispose<Credits>((ref) {
  ref.watch(tenantIdProvider);
  return ref.watch(billingRepositoryProvider).credits();
});

final packPaymentsProvider =
    FutureProvider.autoDispose<List<ManualPaymentSubmission>>(
      (ref) => ref.watch(billingRepositoryProvider).packPayments(),
    );

// --------------------------------------------------------------------------- //
// Account
// --------------------------------------------------------------------------- //

final devicesProvider = FutureProvider<List<DeviceInfo>>((ref) {
  return ref.watch(accountRepositoryProvider).devices();
});

final notificationPreferencesProvider = FutureProvider<NotificationPreferences>(
  (ref) => ref.watch(accountRepositoryProvider).notificationPreferences(),
);

final privacyStatusProvider = FutureProvider<PrivacyStatus>((ref) {
  return ref.watch(accountRepositoryProvider).privacy();
});

final exportsProvider = FutureProvider<List<ExportJob>>((ref) {
  return ref.watch(accountRepositoryProvider).exports();
});
