import { estimateCommission } from './commission.ts';

/**
 * The homepage calculator's maths, all in paisa. One order is counted by the same sum as every
 * deal (`lib/commission.ts`): the commission on the price after the buyer's discount, and the fee
 * on top of the commission. A month is 4.3 weeks of such orders. Nothing is rounded to a taka
 * here: only the number on the screen is.
 */

export const BUYER_DISCOUNT_BPS = 1000;
/** 4.3 weeks a month, in tenths, so a month of whole paisa stays exact. */
const WEEK_TENTHS = 43;

export interface Month {
  orders: number;
  salesPaisa: number;
  commissionPaisa: number;
  feePaisa: number;
  /** What the shop pays in all: the creators and the fee. */
  totalPaisa: number;
}

/** `price` in taka, `rate` in percent, as the sliders have them. */
export function calcMonth(price: number, rate: number, perWeek: number, feeBps = 0): Month {
  const one = estimateCommission({ basis: 'PERCENT', rate_bps: rate * 100, customer_discount_bps: BUYER_DISCOUNT_BPS }, price * 100, { feeBps });
  const month = (each: number) => (each * perWeek * WEEK_TENTHS) / 10;
  return { orders: month(1), salesPaisa: month(one.basePaisa), commissionPaisa: month(one.commissionPaisa), feePaisa: month(one.feePaisa), totalPaisa: month(one.sellerCostPaisa) };
}

/** A sum as the page writes it: whole taka, rounded once, here. */
export const wholeTaka = (paisa: number): number => Math.round(paisa / 100) * 100;

/** The example order: one ৳1,800 bag, 12% for the creator, in the picture and in the two endings. */
export const PARCEL = { pricePaisa: 180_000, rateBps: 1200 } as const;
export const EARN_PAISA = (PARCEL.pricePaisa * PARCEL.rateBps) / 10_000;
