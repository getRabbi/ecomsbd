import 'package:flutter/foundation.dart';

/// What a deal pays, worked out on the phone (QA-02): the posting form's preview and
/// cards that only have the terms. The API's `per_delivered_paisa` comes from the
/// settlement engine; this is the same sum in whole paisa and basis points, held to the
/// same cases (`backend/tests/fixtures/commission_estimates.json`) as the web's.
@immutable
class CommissionEstimate {
  const CommissionEstimate({
    required this.basePaisa,
    required this.commissionPaisa,
    required this.bonusPaisa,
    required this.feePaisa,
  });

  /// What the rate applies to: the price after the buyer's discount.
  final int basePaisa;

  /// The creator's gross commission, after the cap and without the bonus.
  final int commissionPaisa;
  final int bonusPaisa;

  /// ecomsbd's fee: the seller's, on top. It never lowers the creator's part.
  final int feePaisa;

  int get sellerCostPaisa => commissionPaisa + bonusPaisa + feePaisa;
}

/// What the buyer's code takes off, rounded down.
int buyerDiscountPaisa(int valuePaisa, int discountBps) =>
    valuePaisa * discountBps ~/ 10000;

/// The commission on one delivered order. [priceIsDiscounted]: the price already has the
/// buyer's discount off, so it is not taken again.
CommissionEstimate estimateCommission(
  Map<String, dynamic> terms,
  int pricePaisa, {
  int units = 1,
  int deliveredBefore = 0,
  bool newCustomer = false,
  int feeBps = 0,
  bool priceIsDiscounted = false,
}) {
  int whole(Object? value) => (value as num?)?.toInt() ?? 0;
  final value = pricePaisa <= 0 ? 0 : pricePaisa * units;
  final base = priceIsDiscounted
      ? value
      : value -
            buyerDiscountPaisa(value, whole(terms['customer_discount_bps']));
  int commission;
  if (terms['basis'] == 'FIXED') {
    commission = whole(terms['fixed_paisa_per_unit']) * units;
  } else {
    var rate = whole(terms['rate_bps']);
    for (final tier in terms['tiers'] as List<dynamic>? ?? const <dynamic>[]) {
      final step = tier as Map<String, dynamic>;
      if (whole(step['min_delivered_in_month']) <= deliveredBefore) {
        rate = whole(step['rate_bps']);
      }
    }
    commission = base * rate ~/ 10000;
  }
  var bonus = newCustomer ? whole(terms['new_customer_bonus_paisa']) : 0;
  if (terms['cap_paisa_per_order'] case final num cap) {
    if (commission > cap) commission = cap.toInt();
    if (bonus > cap - commission) bonus = cap.toInt() - commission;
  }
  return CommissionEstimate(
    basePaisa: base,
    commissionPaisa: commission,
    bonusPaisa: bonus,
    feePaisa: ((commission + bonus) * feeBps + 5000) ~/ 10000,
  );
}
