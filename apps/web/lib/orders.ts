/**
 * Order shapes the composer, paste detector and order drawer share.
 *
 * Mirrors `backend/app/api/v1/commerce_schemas.py`. Nothing here decides
 * anything: the parser, duplicate detection, the state machine and every
 * total belong to the API.
 */

export interface ParsedItem {
  name: string;
  quantity: number;
  size: string | null;
  color: string | null;
  unit_price_paisa: number | null;
  /** The catalogue match, same shape as a chat draft item's (launch run 18). */
  match?: { status?: string; unit_price_paisa?: number | null } | null;
}

/**
 * The paste priced like a chat draft (launch run 18): the COD stated in the
 * chat (`PARSED`, never replaced), else one worked out (`CATALOG`) from the
 * prices written in the chat or the catalogue's, plus one delivery charge.
 * `CHAT_MISMATCH` = a stated COD far from that calculation.
 */
export interface ParsePricing {
  cod_amount_paisa: number | null;
  cod_source: 'PARSED' | 'CATALOG' | 'CHAT_MISMATCH' | null;
  delivery_fee_paisa: number | null;
  warnings: string[];
}

export interface ParseResult {
  customer_name: string | null;
  phones: string[];
  selected_phone: string | null;
  address: string | null;
  items: ParsedItem[];
  /** The COD the message states. A sum nobody wrote is only in `pricing`. */
  cod_amount_paisa: number | null;
  /** QA-13; absent from an older API. The charge the message states, never an item. */
  delivery_fee_paisa?: number | null;
  delivery_included?: boolean;
  items_total_paisa?: number | null;
  calculated_paisa?: number | null;
  /** What the message says was paid already; absent from an older API. */
  paid_paisa?: number | null;
  /** Total, paid and due disagree or leave a doubt: the seller says yes to the COD first. */
  confirm_cod?: boolean;
  uncertain_fields?: string[];
  notes: string | null;
  confidence: Record<string, number>;
  parser: string;
  warnings: string[];
  needs_phone_selection: boolean;
  is_low_confidence: boolean;
  source_text: string;
  /** Absent from an API older than launch run 18. */
  pricing?: ParsePricing | null;
}

/**
 * The composer's prefill for a paste: the same mapping as a chat draft's
 * (Inbox review, quick-order page), so a paste gets the catalogue price and
 * the zone charge, and a COD stated in the chat is kept as it was.
 */
export function pastePrefill(result: ParseResult, text: string): OrderPrefill {
  return {
    phone: result.selected_phone ?? undefined,
    phones: result.phones.length > 1 ? result.phones : undefined,
    customer_name: result.customer_name ?? undefined,
    address: result.address ?? undefined,
    items: result.items.map((item) => ({
      name: item.name,
      quantity: item.quantity,
      unit_price_paisa: item.unit_price_paisa ?? item.match?.unit_price_paisa ?? null,
      variant_label: [item.size, item.color].filter(Boolean).join(' / ') || null,
    })),
    cod_amount_paisa: result.pricing ? result.pricing.cod_amount_paisa : result.cod_amount_paisa,
    delivery_fee_paisa: result.pricing?.delivery_fee_paisa ?? null,
    note: result.notes ?? undefined,
    source_text: result.source_text || text,
    channel: 'PASTE_PARSE',
  };
}

/** What the paste box says about money: what was written, and what is only added up. */
export function pasteMoney(result: ParseResult) {
  const { pricing } = result;
  const cod = pricing ? pricing.cod_amount_paisa : result.cod_amount_paisa;
  const calculated = result.calculated_paisa ?? null;
  const written = cod !== null && pricing?.cod_source !== 'CATALOG';
  const paid = result.paid_paisa ?? null;
  // What the prices say is still to collect.
  const left = calculated === null ? null : calculated - (paid ?? 0);
  return {
    itemsTotal: result.items_total_paisa ?? null,
    delivery: pricing?.delivery_fee_paisa ?? null,
    deliveryIncluded: Boolean(result.delivery_included),
    cod,
    paid,
    /** The COD is worked out from payment lines, or they disagree: it is asked, not told. */
    confirm: Boolean(result.confirm_cod),
    written,
    /** The sum beside a written COD that is not the same: shown, never swapped in. */
    differs: written && left !== null && left !== cod ? left : null,
  };
}

const PARSE_NOTES: Record<string, string> = {
  'No Bangladeshi mobile number found': 'noPhone',
  'No delivery address recognised': 'noAddress',
  'Only a district found — add the full address': 'districtOnly',
  'No product line recognised': 'noItems',
  'Several amounts found — check the COD value': 'severalAmounts',
  'No total is written — the amount is the prices added up, check it': 'notWritten',
  'One amount for several pieces — check if it is for one or for all': 'oneOrAll',
  'Delivery charge is written separately — check that the COD includes it': 'deliverySeparate',
  'Delivery charge is not clear — check it': 'deliveryUnclear',
  'An advance or a discount is mentioned — check the COD': 'takenOff',
  'The amounts for total, paid and due do not add up — check the COD': 'paymentConflict',
  'The message says all of it is paid — check that nothing is left to collect': 'paidInFull',
  'Could not read this text. Please enter the order manually.': 'unreadable',
};

/** The parser's own English sentence as a string key, so it reads in both languages. */
export function parseNoteKey(warning: string): `pd.w.${string}` | null {
  if (/^\d+ phone numbers found/.test(warning)) return 'pd.w.severalPhones';
  const key = PARSE_NOTES[warning];
  return key ? `pd.w.${key}` : null;
}

export interface DuplicateCandidate {
  order_id: string;
  order_number: string;
  status: string;
  cod_amount_paisa: number;
  hours_ago: number;
  reasons: string[];
  matching_item_names: string[];
  is_strong: boolean;
}

export interface DuplicateCheck {
  possible_duplicate: boolean;
  message: string;
  window_hours: number;
  candidates: DuplicateCandidate[];
}

export interface RiskCheck {
  found: boolean;
  customer_id: string | null;
  name: string | null;
  phone_masked: string | null;
  state: string;
  order_count: number;
  delivered_count: number;
  returned_count: number;
  cancelled_count: number;
  terminal_count: number;
  success_rate_basis_points: number | null;
  first_order_at: string | null;
  last_order_at: string | null;
  reasons: string[];
  checks_remaining: number | null;
  in_transit_count: number;
}

/** Everything the composer can start from: blank, a paste, or a chat draft. */
export interface OrderPrefill {
  phone?: string;
  phones?: string[];
  customer_name?: string;
  address?: string;
  items?: { name: string; quantity: number; unit_price_paisa: number | null; variant_label?: string | null; product_id?: string; variant_id?: string; ambiguous?: boolean }[];
  cod_amount_paisa?: number | null;
  /** A chat draft's zone charge (its COD already includes it). */
  delivery_fee_paisa?: number | null;
  note?: string;
  source_text?: string;
  channel?: 'MANUAL' | 'PASTE_PARSE';
  /** Confirm through the chat-order endpoint, so the draft is linked to the order. */
  chatDraftId?: string;
  /** V5 WP-M3.1: a creator's promo code (the chat's, or typed by the seller). */
  creator_code?: string;
}

/**
 * Which status moves to offer as buttons.
 *
 * A hint mirroring the backend's `ORDER_TRANSITIONS`, used only to choose
 * buttons; the API re-checks every move and refuses an illegal one with a
 * reason. Fulfilment (`FULFILLMENT_STARTED`) and completion are reached
 * through booking/dispatch and the parcel outcome, never a bare status edit,
 * so they are not offered here.
 */
export const STATUS_MOVES: Record<string, string[]> = {
  DRAFT: ['CONFIRMED', 'CANCELLED'],
  CONFIRMED: ['PACKED', 'CANCELLED'],
  PACKED: ['CONFIRMED', 'CANCELLED'],
};

/** Whether the order's items and delivery details may still be edited. */
export function isEditable(status: string): boolean {
  return status === 'DRAFT' || status === 'CONFIRMED' || status === 'PACKED';
}

export const RETURN_REASONS = [
  'CUSTOMER_UNREACHABLE',
  'CUSTOMER_REFUSED',
  'WRONG_PRODUCT',
  'WRONG_SIZE',
  'DAMAGED',
  'DELAYED_DELIVERY',
  'CHANGED_MIND',
  'SUSPECTED_INVALID_ORDER',
  'COURIER_ISSUE',
  'MERCHANT_ISSUE',
  'OTHER',
] as const;

/** Taka typed by a seller → integer paisa, without a float in between. */
export function takaToPaisa(value: string): number | null {
  const trimmed = value.trim().replaceAll(',', '');
  if (!trimmed) return null;
  const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(trimmed);
  if (!match) return null;
  return Number(match[1]) * 100 + Number((match[2] ?? '').padEnd(2, '0'));
}

/** Integer paisa → the plain taka text an input shows. */
export function paisaToTaka(paisa: number | null | undefined): string {
  if (paisa === null || paisa === undefined) return '';
  const whole = Math.trunc(paisa / 100);
  const fraction = Math.abs(paisa % 100);
  return fraction ? `${whole}.${String(fraction).padStart(2, '0')}` : String(whole);
}

/** A client request id (a UUID, as the API expects), so a double-submit creates one thing. */
export function newClientId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) {
    return crypto.randomUUID();
  }
  const hex = Array.from({ length: 32 }, () => Math.floor(Math.random() * 16).toString(16)).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-4${hex.slice(13, 16)}-a${hex.slice(17, 20)}-${hex.slice(20)}`;
}

/** The API's message for a failed action, or the error's own text. */
export function errorMessage(error: unknown): string {
  if (error instanceof Error) return error.message;
  return String(error);
}
