/**
 * The homepage calculator's maths. Commission is paid on the price after the buyer's discount,
 * and only on delivered orders; the fee is a part of the commission, on top of it; a month is
 * 4.3 weeks.
 */

export const BUYER_DISCOUNT = 0.1;
export const WEEKS_A_MONTH = 4.3;

export function calcMonth(price: number, rate: number, perWeek: number, feeBps = 0): { orders: number; sales: number; commission: number; fee: number } {
  const orders = perWeek * WEEKS_A_MONTH;
  const perOrder = Math.round((price * (1 - BUYER_DISCOUNT) * rate) / 100);
  const commission = perOrder * perWeek * WEEKS_A_MONTH;
  return { orders, sales: price * (1 - BUYER_DISCOUNT) * perWeek * WEEKS_A_MONTH, commission, fee: (commission * feeBps) / 10_000 };
}

/** The example order: one ৳1,800 bag, 12% for the creator, in the picture and in the two endings. */
export const PARCEL = { pricePaisa: 180_000, rateBps: 1200 } as const;
export const EARN_PAISA = (PARCEL.pricePaisa * PARCEL.rateBps) / 10_000;
