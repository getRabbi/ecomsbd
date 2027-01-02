/**
 * Staff words for payments made on the EPS page. No value imports, so `npm test` can load it.
 */

export type OnlineRowState = 'CREATED' | 'PENDING' | 'PAID' | 'EXPIRED' | 'REVIEW' | 'REFUNDED';

/** `GET /admin/online-payments`: safe references only, no buyer detail. */
export interface StaffOnlinePayment {
  id: string;
  tenant_id: string;
  shop_name: string | null;
  merchant_txn_id: string;
  state: OnlineRowState;
  purpose: string;
  item: string;
  amount_paisa: number;
  environment: string;
  reason: string | null;
  last_result: string | null;
  checks: number;
  last_checked_at: string | null;
  next_check_at: string | null;
  created_at: string;
  paid_at: string | null;
  submission_id: string | null;
  eps_txn_id: string | null;
  financial_entity: string | null;
  evidence: Record<string, unknown> | null;
  recoverable: boolean;
  refundable_paisa: number | null;
  refund_requested_at: string | null;
  refunded_at: string | null;
  refund_reference: string | null;
  refund_note: string | null;
  refunded_by: string | null;
  refund_result: Record<string, unknown> | null;
  closed_at: string | null;
}

export interface StaffOnlineDetail {
  payment: StaffOnlinePayment;
  other_claim: { id: string; method: string; trx_id: string; state: string } | null;
  timeline: { at: string; event: string; by: string | null; note: string | null }[];
}

export interface OnlineDay {
  day: string;
  paid_count: number;
  paid_paisa: number;
  refunded_count: number;
  refunded_paisa: number;
  unresolved_count: number;
  unresolved_paisa: number;
}

/** How a payment was made. A method we do not know is said to be unknown, never bKash. */
export function methodName(method: string): string {
  switch (method) {
    case 'BKASH':
      return 'bKash';
    case 'NAGAD':
      return 'Nagad';
    case 'EPS':
      return 'Online payment (EPS)';
    default:
      return `Other (${method.toLowerCase()})`;
  }
}

/** REVIEW stands first, as in the list. */
export const ONLINE_STATES: Record<'' | OnlineRowState, string> = {
  '': 'All, review first',
  REVIEW: 'Review',
  PENDING: 'Being checked',
  PAID: 'Paid',
  EXPIRED: 'Not paid',
  REFUNDED: 'Refunded',
  CREATED: 'Not started',
};

export const ONLINE_PURPOSES: Record<string, string> = {
  '': 'Everything',
  PLAN: 'Plans',
  CREDIT_PACK: 'SMS and call packs',
  MARKET_FEE: 'Fee invoices',
  MARKET_WALLET: 'Wallets for creators',
};

const REASONS: Record<string, string> = {
  PAID_TWICE: 'This purchase was already paid with another payment. Return this one in full.',
  EPS_ID_REUSED: 'EPS gave a transaction id that another payment already has.',
  SHOP_GONE: 'The shop was closed or deleted before the money came.',
  INVOICE_CHANGED: 'The invoice changed or was paid in another way.',
  MANUAL_CLAIM_WAITING: 'The seller also sent a TrxID for this invoice. Decide that one first.',
  GRANT_FAILED: 'The money came, but giving the purchase failed. Check again to deliver it.',
  OTHER_AMOUNT: 'EPS says another amount than we asked for.',
  AMOUNT_UNREADABLE: 'EPS did not send a readable amount.',
  OTHER_PAYMENT: "EPS answered about another payment, so this one's money is not confirmed.",
  OTHER_ORDER: 'The order number in the answer is not ours.',
  OTHER_TRANSACTION: 'The transaction id in the answer is not the one we started.',
  OTHER_MERCHANT: 'The answer names another merchant.',
  OTHER_STORE: 'The answer names another store.',
  OTHER_CURRENCY: 'The answer names another currency.',
  NOT_A_PURCHASE: 'The answer is not about a purchase.',
  SUCCESS_WITH_ERROR: 'EPS said success and an error at the same time.',
  CONTRADICTORY_ANSWER: 'The answer contradicts itself.',
  EPS_ID_UNREADABLE: "EPS's transaction id could not be read.",
};

export function reasonText(reason: string | null): string | null {
  if (!reason) return null;
  return REASONS[reason] ?? reason.toLowerCase().replace(/_/g, ' ');
}

const EVENTS: Record<string, string> = {
  started: 'Payment page opened',
  not_started: 'Payment page did not open',
  paid: 'Paid and delivered',
  review: 'Sent to review',
  expired: 'No payment seen in time',
  checked: 'Checked again by staff',
  refund_requested: 'Refund asked for in the EPS dashboard',
  refunded: 'Refund recorded',
  closed: 'Closed: no money found',
};

export const eventText = (event: string): string => EVENTS[event] ?? event.replace(/_/g, ' ');

const KEPT: Record<string, string> = {
  NO_PLAN: 'there is no plan of this payment any more',
  CHANGED_SINCE: 'something else holds it up now',
  ALREADY_ENDED: 'it had already ended',
  EARLIER_TIME_LEFT: 'time paid before this payment is left',
  TRIAL_LEFT: 'the free trial still runs',
};

/** What recording the refund did to the purchase, in words. */
export function refundEffect(result: Record<string, unknown> | null): string | null {
  if (!result) return null;
  switch (result.kind) {
    case 'NOT_DELIVERED':
      return 'Nothing was delivered for this payment, so nothing was taken back';
    case 'PACK':
      return `${String(result.taken_back)} units taken back, ${String(result.already_used)} were already used`;
    case 'PACK_MISSING':
      return 'The pack was not found, so nothing was taken back';
    case 'WALLET':
      return `৳${Number(result.taken_paisa) / 100} taken out of the wallet, ৳${Number(result.used_paisa) / 100} was already set aside or paid to creators`;
    case 'INVOICE_KEPT':
      return 'The invoice stays paid';
    case 'PLAN_ENDED':
      return 'The plan ended';
    case 'PLAN_KEPT':
      return `The plan stays: ${KEPT[String(result.why)] ?? 'look at the shop'}`;
    default:
      return String(result.kind);
  }
}

/** What writing down a refund will do, before the button is pressed. */
export function refundWill(row: Pick<StaffOnlinePayment, 'state'> & { purpose?: string }): string {
  if (row.state !== 'REVIEW' && row.purpose === 'MARKET_WALLET') {
    return 'Only what is still free in the wallet is taken back. Look at the wallet before you refund it in EPS: money that is set aside or paid to creators is not free.';
  }
  return row.state === 'REVIEW'
    ? 'Nothing was delivered for this payment, so nothing is taken back.'
    : 'What is left of the purchase is then taken back at once.';
}

export type OnlineAction = 'check' | 'refund-requested' | 'refunded' | 'close';

/** The buttons that make sense now; the server decides again. */
export function onlineActions(row: Pick<StaffOnlinePayment, 'state' | 'refundable_paisa' | 'refund_requested_at' | 'closed_at' | 'paid_at'>): OnlineAction[] {
  if (row.state === 'REFUNDED') return [];
  const out: OnlineAction[] = [];
  if (row.state !== 'PAID') out.push('check');
  if (row.refundable_paisa !== null) {
    if (!row.refund_requested_at) out.push('refund-requested');
    out.push('refunded');
  }
  if (row.state === 'REVIEW' && !row.paid_at && !row.closed_at) out.push('close');
  return out;
}
