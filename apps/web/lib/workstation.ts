/** The Workstation's first screen (seller final, D21): `GET /v1/workstation/today`. */
import type { SellerOrder } from './seller-orders';

/** `GET /orders?desk=`: the list behind a number of the first screen. */
export const DESK_STEPS = ['new', 'pack', 'hand', 'way', 'stuck', 'today'] as const;

export interface CallOrder extends Omit<SellerOrder, 'creator' | 'commission_paisa' | 'courier' | 'tracking_code' | 'parcel'> {
  channel: string;
  /** Null: it came from Facebook, the website or by hand. */
  creator: SellerOrder['creator'] | null;
  /** This buyer with this shop: parcels taken, parcels that came back. */
  taken: number;
  came_back: number;
}

export interface CourierCash {
  courier: string;
  paisa: number;
  parcels: number;
  late_paisa: number;
  /** The oldest parcel's days. */
  days: number;
}

export interface WorkstationDay {
  steps: {
    new: { count: number; waiting: number };
    pack: { count: number; short: number };
    hand: { count: number };
    way: { count: number; stuck: number };
    today: { count: number; cod_paisa: number };
  };
  waiting_hours: number;
  call_first: CallOrder[];
  /** Null: this person may not see money. */
  cash: CourierCash[] | null;
}

/** The buyer in two words: never bought here, takes the parcels, or sends them back. */
export function buyerPast(order: Pick<CallOrder, 'taken' | 'came_back'>): { tone: 'plain' | 'good' | 'bad' | 'wait'; key: 'new' | 'taken' | 'back'; n: number; all: number } {
  const all = order.taken + order.came_back;
  if (!all) return { tone: 'plain', key: 'new', n: 0, all };
  if (!order.came_back) return { tone: 'good', key: 'taken', n: order.taken, all };
  return { tone: order.came_back * 2 >= all ? 'bad' : 'wait', key: 'back', n: order.came_back, all };
}

/** Where an order without a creator came from. */
export function fromWhere(channel: string): 'facebook' | 'whatsapp' | 'website' | 'file' | 'hand' {
  switch (channel) {
    case 'MESSENGER':
      return 'facebook';
    case 'WHATSAPP':
      return 'whatsapp';
    case 'API':
      return 'website';
    case 'CSV_IMPORT':
      return 'file';
    default:
      return 'hand';
  }
}

/** The panel of the creator orders shows this order too. */
export function asSellerOrder(order: CallOrder): SellerOrder {
  return { ...order, creator: order.creator ?? { name: null, handle: null }, commission_paisa: null, courier: null, tracking_code: null, parcel: 'NOT_BOOKED' };
}
