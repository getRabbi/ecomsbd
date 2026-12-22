import '../../core/api/api_client.dart';
import '../../core/money.dart';
import 'manual_payment.dart';
import 'models.dart';
import 'plans.dart';

/// Fees, offers, codes and SMS / call packs, over the API.
///
/// Deliberately **not** a `CachingRepository`: a cached "20 SMS left" or a cached
/// price is wrong money. When it cannot be read, the screen says so.
class BillingRepository {
  const BillingRepository(this._api);

  final ApiClient _api;

  /// [type] is `COMMISSION`, `SPONSOR` or `HIRE`; [amountPaisa] what the creator gets.
  Future<DealQuote> quote(String type, int amountPaisa) async =>
      DealQuote.fromJson(
        await _api.get(
          '/promotions/quote',
          query: <String, dynamic>{'type': type, 'amount': amountPaisa},
        ),
      );

  Future<MyOffers> offers() async =>
      MyOffers.fromJson(await _api.get('/promotions/mine'));

  Future<CodeAnswer> code(
    String code, {
    required bool apply,
    required Map<String, dynamic> context,
  }) async => CodeAnswer.fromJson(
    await _api.post(
      '/promotions/code/${apply ? 'apply' : 'check'}',
      body: <String, dynamic>{'code': code.trim(), 'context': context},
    ),
  );

  /// Texts a code; the answer is the challenge to send back with it.
  Future<String> startPhone(String phone) async {
    final json = await _api.post(
      '/promotions/phone/start',
      body: <String, dynamic>{'phone': normalizeDigits(phone.trim())},
    );
    return json['challenge_id'] as String;
  }

  Future<void> verifyPhone(String challengeId, String code) => _api.post(
    '/promotions/phone/verify',
    body: <String, dynamic>{
      'challenge_id': challengeId,
      'code': normalizeDigits(code.trim()),
    },
  );

  Future<PublicPricing?> pricing() async =>
      PublicPricing.fromConfig(await _api.get('/public/site-config'));

  Future<PackShelf> packs() async =>
      PackShelf.fromJson(await _api.get('/billing/packs'));

  Future<List<ManualPaymentSubmission>> packPayments() async {
    final rows = await _api.getList('/billing/manual-payments');
    return <ManualPaymentSubmission>[
      for (final row in rows)
        if ((row as Map<String, dynamic>)['pack_code'] != null)
          ManualPaymentSubmission.fromJson(row),
    ];
  }

  /// Records the claim; nothing is granted until an operator checks it.
  Future<void> payPack({
    required String packCode,
    required String method,
    required String payerNumber,
    required String trxId,
  }) => _api.post(
    '/billing/packs/pay',
    body: <String, dynamic>{
      'pack_code': packCode,
      'method': method,
      'payer_number': normalizeDigits(payerNumber.trim()),
      'trx_id': cleanTrxId(trxId),
    },
  );

  /// Plans (Q3): the plans, this shop's plan, the trial and how it may pay.
  Future<PlanOptions> planOptions() async =>
      PlanOptions.fromJson(await _api.get('/billing/plan-options'));

  /// SMS and calls left, by source, and about how many days.
  Future<Credits> credits() async =>
      Credits.fromJson(await _api.get('/billing/credits'));

  /// Starts the free trial; the phone must be proved first.
  Future<void> startTrial() => _api.post('/billing/plans/trial');

  /// Records the TrxID for a plan; an operator checks it before the plan starts.
  Future<void> payPlan({
    required String planCode,
    required String period,
    required String method,
    required String payerNumber,
    required String trxId,
  }) => _api.post(
    '/billing/plans/pay',
    body: <String, dynamic>{
      'plan_code': planCode,
      'period': period,
      'method': method,
      'payer_number': normalizeDigits(payerNumber.trim()),
      'trx_id': cleanTrxId(trxId),
    },
  );

  /// The server asks Google, adds the credit once and consumes the purchase.
  Future<void> verifyPlayPack({
    required String purchaseToken,
    required String productId,
  }) => _api.post(
    '/billing/packs/play-verify',
    body: <String, dynamic>{
      'purchase_token': purchaseToken,
      'product_id': productId,
    },
  );
}
