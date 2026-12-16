/**
 * Site polish S4: the homepage calculator's maths (HomeDesktop.dc.html).
 * Commission is paid on the price after the buyer's discount, and only on
 * delivered orders; a month is 4.3 weeks.
 */

export const BUYER_DISCOUNT = 0.1;
export const WEEKS_A_MONTH = 4.3;

export function calcMonth(price: number, rate: number, perWeek: number): { sales: number; commission: number } {
  const perOrder = Math.round((price * (1 - BUYER_DISCOUNT) * rate) / 100);
  return {
    sales: price * (1 - BUYER_DISCOUNT) * perWeek * WEEKS_A_MONTH,
    commission: perOrder * perWeek * WEEKS_A_MONTH,
  };
}
