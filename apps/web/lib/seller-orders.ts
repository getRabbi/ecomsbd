import { csvText } from './seller-pay.ts';
import { amountText } from './withdraw.ts';

/** Orders that a creator brought (seller final, S6, D20): `GET /v1/market/seller-orders`. */
export const STEPS = ['confirm', 'ship', 'way', 'delivered', 'returned', 'cancelled'] as const;
export type Step = (typeof STEPS)[number];
export const RANGES = ['7', '30', '90', 'all'] as const;
export type Range = (typeof RANGES)[number];

export interface SellerOrder {
  id: string;
  order_number: string;
  created_at: string;
  step: Step;
  status: string;
  customer_id: string | null;
  buyer: string | null;
  phone_masked: string | null;
  area: string | null;
  district: string | null;
  product: string | null;
  quantity: number;
  more: number;
  image_url: string | null;
  price_paisa: number;
  cod_paisa: number;
  creator: { name: string | null; handle: string | null; avatar_url?: string | null };
  /** 0 once it came back or was cancelled; null before there is one. */
  commission_paisa: number | null;
  courier: string | null;
  tracking_code: string | null;
  parcel: string;
}

export interface SellerOrders {
  items: SellerOrder[];
  next_cursor: string | null;
  counts: Record<Step, { count: number; sales_paisa: number }>;
  total: number;
  creators: { handle: string | null; name: string | null }[];
}

export const stepOf = (raw: string | null): Step | null => STEPS.find((step) => step === raw) ?? null;
export const rangeOf = (raw: string | null): Range => RANGES.find((range) => range === raw) ?? '30';

/** A parcel the shop took itself: it says by hand how that ended. */
export function byHand(order: Pick<SellerOrder, 'step' | 'courier'>): boolean {
  return order.step === 'way' && order.courier === 'manual';
}

export const placeOf = (order: Pick<SellerOrder, 'area' | 'district'>): string => [order.area, order.district].filter(Boolean).filter((part, index, all) => all.indexOf(part) === index).join(', ');

/** The orders of the page as a file. The phone number stays masked. */
export function ordersCsv(rows: readonly SellerOrder[], head: string[], step: (order: SellerOrder) => string): string {
  return csvText(
    head,
    rows.map((order) => [
      order.order_number,
      new Date(order.created_at).toLocaleDateString('en-CA', { timeZone: 'Asia/Dhaka' }),
      order.buyer ?? '',
      order.phone_masked ?? '',
      placeOf(order),
      `${order.product ?? ''}${order.quantity > 1 ? ` x${order.quantity}` : ''}${order.more ? ` +${order.more}` : ''}`,
      order.creator.name ?? '',
      amountText(order.price_paisa),
      order.commission_paisa === null ? '' : amountText(order.commission_paisa),
      step(order),
    ]),
  );
}
