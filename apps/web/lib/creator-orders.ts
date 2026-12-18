import type { OrderSummary } from './types.ts';

/**
 * Network-first D6: Deals › "Orders from creators", the money loop inside the
 * network. One filter per step of "Confirm → Ship → Delivered: commission counts".
 */
export type OrderStep = 'confirm' | 'ship' | 'way' | 'delivered' | 'returned' | 'cancelled';

export const ORDER_STEPS: readonly Exclude<OrderStep, 'cancelled'>[] = ['confirm', 'ship', 'way', 'delivered', 'returned'];

const ON_THE_WAY = new Set(['BOOKING', 'BOOKING_UNKNOWN', 'BOOKED', 'PICKED_UP', 'IN_TRANSIT', 'OUT_FOR_DELIVERY']);
const DELIVERED = new Set(['DELIVERED', 'PARTIAL_DELIVERED']);
const RETURNED = new Set(['RETURN_REQUESTED', 'RETURNING', 'RETURNED', 'LOST', 'DAMAGED', 'CANCELLED_AT_COURIER']);

/** Where one order with a creator stands. */
export function orderStep(order: Pick<OrderSummary, 'status' | 'fulfillment_state'>): OrderStep {
  const parcel = order.fulfillment_state ?? 'NOT_BOOKED';
  if (DELIVERED.has(parcel)) return 'delivered';
  if (RETURNED.has(parcel)) return 'returned';
  if (ON_THE_WAY.has(parcel)) return 'way';
  if (order.status === 'CANCELLED') return 'cancelled';
  if (order.status === 'DRAFT') return 'confirm';
  return 'ship';
}

/** Counts per filter chip. */
export function stepCounts(orders: Pick<OrderSummary, 'status' | 'fulfillment_state'>[]): Record<OrderStep, number> {
  const counts: Record<OrderStep, number> = { confirm: 0, ship: 0, way: 0, delivered: 0, returned: 0, cancelled: 0 };
  for (const order of orders) counts[orderStep(order)] += 1;
  return counts;
}

/** A hand-shipped parcel the seller closes by hand: delivered or returned. */
export function closesByHand(order: Pick<OrderSummary, 'courier_provider' | 'fulfillment_state'>): boolean {
  return order.courier_provider === 'manual' && ON_THE_WAY.has(order.fulfillment_state ?? '');
}
