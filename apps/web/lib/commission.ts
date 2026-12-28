/**
 * What a deal pays, worked out in the browser (QA-02): the wizard's preview while
 * the seller is still choosing, and cards that only have the terms.
 *
 * The API's own answer (`per_delivered_paisa`) comes from the settlement engine
 * (`backend/app/commissions/estimate.py`). This is the same sum in whole paisa and
 * basis points, and `tests/commission.test.mjs` holds it to the same cases:
 * `backend/tests/fixtures/commission_estimates.json`.
 */

export interface CommissionTerms {
  basis?: string | null;
  rate_bps?: number | null;
  fixed_paisa_per_unit?: number | null;
  tiers?: { min_delivered_in_month: number; rate_bps: number }[] | null;
  cap_paisa_per_order?: number | null;
  new_customer_bonus_paisa?: number | null;
  customer_discount_bps?: number | null;
}

export interface Estimate {
  /** What the rate applies to: the price after the buyer's discount. */
  basePaisa: number;
  /** The creator's gross commission, after the cap and without the bonus. */
  commissionPaisa: number;
  bonusPaisa: number;
  /** ecomsbd's fee: the seller's, on top. It never lowers the creator's part. */
  feePaisa: number;
  sellerCostPaisa: number;
}

/** What the buyer's code takes off, rounded down. */
export function buyerDiscountPaisa(valuePaisa: number, discountBps: number): number {
  return Math.floor((valuePaisa * discountBps) / 10_000);
}

/** The commission on one delivered order. */
export function estimateCommission(
  terms: CommissionTerms,
  pricePaisa: number,
  options: {
    units?: number;
    deliveredBefore?: number;
    newCustomer?: boolean;
    feeBps?: number;
    /** The price already has the buyer's discount off, so it is not taken again. */
    priceIsDiscounted?: boolean;
  } = {},
): Estimate {
  const { units = 1, deliveredBefore = 0, newCustomer = false, feeBps = 0, priceIsDiscounted = false } = options;
  const value = Math.max(0, pricePaisa * units);
  const basePaisa = value - (priceIsDiscounted ? 0 : buyerDiscountPaisa(value, terms.customer_discount_bps ?? 0));
  let commission: number;
  if (terms.basis === 'FIXED') {
    commission = (terms.fixed_paisa_per_unit ?? 0) * units;
  } else {
    let rate = terms.rate_bps ?? 0;
    for (const tier of terms.tiers ?? []) if (tier.min_delivered_in_month <= deliveredBefore) rate = tier.rate_bps;
    commission = Math.floor((basePaisa * rate) / 10_000);
  }
  let bonus = newCustomer ? (terms.new_customer_bonus_paisa ?? 0) : 0;
  const cap = terms.cap_paisa_per_order;
  if (cap != null) {
    commission = Math.min(commission, cap);
    bonus = Math.min(bonus, cap - commission);
  }
  const total = commission + bonus;
  const fee = Math.floor((total * feeBps + 5_000) / 10_000);
  return { basePaisa, commissionPaisa: commission, bonusPaisa: bonus, feePaisa: fee, sellerCostPaisa: total + fee };
}
