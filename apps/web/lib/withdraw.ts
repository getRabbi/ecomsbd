import { inDigits } from './digits.ts';
import type { CreatorBalance, RailOperation, Withdrawal } from './market-money.ts';

/**
 * Taking money out: what the card says, what the panel accepts, and where a withdrawal is.
 * The API decides every state and every sum it moves; this only turns its answer into words
 * and shows the fee the API will ask to see again (`expected_fee_paisa`).
 */
export type PayoutState =
  | 'READY'
  | 'BELOW_MIN'
  | 'COOLDOWN'
  | 'IN_PROGRESS'
  | 'NO_METHOD'
  | 'METHOD_WAIT'
  | 'FAILED'
  | 'NOT_VERIFIED';

const HOUR = 3_600_000;
const DAY = 24 * HOUR;

/** The API's `fee_of`: amount × bps / 10000, half up, in whole paisa. */
export function feeOf(amountPaisa: number, bps: number): number {
  return Math.floor((Math.max(0, amountPaisa) * Math.max(0, bps) + 5_000) / 10_000);
}

/** The state from the API; an older one without it still gets the right button. */
export function stateOf(balance: CreatorBalance, hasMethod: boolean): PayoutState {
  if (balance.state) return balance.state;
  if (!hasMethod) return 'NO_METHOD';
  return balance.available_paisa > 0 && balance.available_paisa >= balance.min_payout_paisa ? 'READY' : 'BELOW_MIN';
}

export type CardAct = 'withdraw' | 'follow' | 'method' | 'verify';

export interface CardView {
  state: PayoutState;
  /** The sentence under the sum: its key ends in this. */
  line: PayoutState | 'paused';
  button: 'withdraw' | 'opensDays' | 'opensHours' | 'follow' | 'addMethod' | 'checkNumber' | 'verify';
  /** For "Opens in …". */
  n: number;
  /** What the button does; `null` = it cannot be pressed. */
  act: CardAct | null;
  /** After a failed one the next can be asked at once. */
  again: boolean;
  /** Waiting days that are over, of how many; `null` = no strip. */
  strip: { done: number; of: number } | null;
}

/** Days (or hours, when less than two days are left) until a time; at least 1. */
function until(iso: string | null | undefined, now: number): { hours: number; days: number } {
  const left = iso ? Date.parse(iso) - now : 0;
  return { hours: Math.max(1, Math.ceil(left / HOUR)), days: Math.max(1, Math.ceil(left / DAY)) };
}

export function cardView(balance: CreatorBalance, hasMethod: boolean, now: number = Date.now()): CardView {
  const state = stateOf(balance, hasMethod);
  const enough = balance.available_paisa > 0 && balance.available_paisa >= balance.min_payout_paisa;
  const paused = balance.paused === true;
  const view: CardView = { state, line: state, button: 'withdraw', n: 0, act: null, again: false, strip: null };
  const days = balance.cooldown_days ?? 0;
  switch (state) {
    case 'READY':
      view.act = 'withdraw';
      if (days > 1 && days <= 14) view.strip = { done: days, of: days };
      break;
    case 'BELOW_MIN':
      break;
    case 'COOLDOWN': {
      const left = until(balance.next_payout_at, now);
      view.button = left.hours <= 24 ? 'opensHours' : 'opensDays';
      view.n = left.hours <= 24 ? left.hours : left.days;
      if (days > 1 && days <= 14) view.strip = { done: Math.max(0, days - left.days), of: days };
      break;
    }
    case 'METHOD_WAIT': {
      const left = until(balance.method_ready_at, now);
      view.button = left.hours <= 48 ? 'opensHours' : 'opensDays';
      view.n = left.hours <= 48 ? left.hours : left.days;
      break;
    }
    case 'IN_PROGRESS':
      view.button = 'follow';
      view.act = 'follow';
      break;
    case 'NO_METHOD':
      view.button = 'addMethod';
      view.act = 'method';
      break;
    case 'FAILED':
      view.button = 'checkNumber';
      view.act = 'method';
      view.again = enough && !paused;
      break;
    case 'NOT_VERIFIED':
      view.button = 'verify';
      view.act = 'verify';
      break;
  }
  // Staff stopped new withdrawals: the button stays shut, the money stays put.
  if (paused && state === 'READY') {
    view.line = 'paused';
    view.act = null;
    view.strip = null;
  }
  return view;
}

/** "Bkash 01700••••98" (as saved) the way people write it: "bKash …", "বিকাশ …". */
export function methodText(masked: string | null | undefined, locale: string): string | null {
  if (!masked) return null;
  const named = masked.replace(/^(bkash|nagad)\b/i, (name) =>
    name.toLowerCase() === 'bkash' ? (locale === 'bn' ? 'বিকাশ' : 'bKash') : locale === 'bn' ? 'নগদ' : 'Nagad',
  );
  return inDigits(named, locale);
}

/** What was typed, as plain digits: Bangla digits too, no separators, at most two decimals. */
export function cleanAmount(raw: string): string {
  const plain = raw.replace(/[০-৯]/g, (d) => String('০১২৩৪৫৬৭৮৯'.indexOf(d))).replace(/[^\d.]/g, '');
  const [whole = '', ...rest] = plain.split('.');
  const taka = whole.replace(/^0+(?=\d)/, '').slice(0, 9);
  return rest.length ? `${taka || '0'}.${rest.join('').slice(0, 2)}` : taka;
}

/** Taka for the amount box: no separators, decimals only when there are some. */
export function amountText(paisa: number): string {
  const rest = paisa % 100;
  return `${Math.trunc(paisa / 100)}${rest ? `.${String(rest).padStart(2, '0')}` : ''}`;
}

export type AmountCheck = 'ok' | 'empty' | 'low' | 'high';

export function checkAmount(paisa: number | null, balance: Pick<CreatorBalance, 'available_paisa' | 'min_payout_paisa'>): AmountCheck {
  if (paisa === null) return 'empty';
  if (paisa > balance.available_paisa) return 'high';
  return paisa < balance.min_payout_paisa ? 'low' : 'ok';
}

/** ৳1,000 and ৳5,000 where they can be taken, then everything. */
export function quickPicks(balance: Pick<CreatorBalance, 'available_paisa' | 'min_payout_paisa'>): { paisa: number; all: boolean }[] {
  const steps = [100_000, 500_000].filter((p) => p >= balance.min_payout_paisa && p < balance.available_paisa);
  return [...steps.map((paisa) => ({ paisa, all: false })), { paisa: balance.available_paisa, all: true }];
}

/** Any amount with the fee shown for it. The API takes the request only at this same fee. */
export function withdrawalFor(amount: number, bps: number, key: string): Withdrawal {
  const fee = feeOf(amount, bps);
  return { key, amount, bps, fee, net: amount - fee };
}

export type StepState = 'done' | 'now' | 'next' | 'failed';
export interface TrackStep {
  key: 'requested' | 'checked' | 'sending' | 'received';
  state: StepState;
  /** Only times the API knows. */
  at: string | null;
}

/** Requested, Checked, Sending, Received. A failed one stops at Sending. */
export function trackSteps(op: Pick<RailOperation, 'status' | 'created_at' | 'completed_at'>): TrackStep[] {
  const reached = { REQUESTED: 1, PROCESSING: 2, FAILED: 2, SUCCEEDED: 4 }[op.status];
  return (['requested', 'checked', 'sending', 'received'] as const).map((key, i) => ({
    key,
    state: i < reached ? 'done' : i > reached ? 'next' : op.status === 'FAILED' ? 'failed' : 'now',
    at: key === 'requested' ? op.created_at : key === 'received' && op.status === 'SUCCEEDED' ? (op.completed_at ?? null) : null,
  }));
}

/** The withdrawals of `/market/rail-operations`, newest first, and the one on its way. */
export function withdrawalsOf(items: RailOperation[] | undefined): { all: RailOperation[]; open: RailOperation | null } {
  const all = (items ?? []).filter((op) => op.kind === 'PAYOUT');
  return { all, open: all.find((op) => op.status === 'REQUESTED' || op.status === 'PROCESSING') ?? null };
}

/** What reached the creator, and the fee that was taken: nothing of either for a failed one. */
export function sumsOf(op: RailOperation): { fee: number; net: number } {
  if (op.status === 'FAILED') return { fee: 0, net: 0 };
  const fee = op.fee_paisa ?? 0;
  return { fee, net: op.net_paisa ?? op.amount_paisa - fee };
}

/** One cell of a CSV: quoted when needed, and never read as a formula by a spreadsheet. */
export function csvCell(value: string): string {
  const safe = /^[=+\-@\t\r]/.test(value) ? `'${value}` : value;
  return /[",\n\r]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
}

/** The withdrawals as a file; sums as plain taka so a spreadsheet can add them. */
export function withdrawalsCsv(ops: RailOperation[], head: string[], status: (op: RailOperation) => string): string {
  const rows = ops.map((op) => {
    const { fee, net } = sumsOf(op);
    return [
      new Date(op.created_at).toLocaleDateString('en-CA', { timeZone: 'Asia/Dhaka' }),
      amountText(op.amount_paisa),
      amountText(fee),
      amountText(net),
      status(op),
      op.trx_ref ?? op.note ?? '',
      op.destination ?? '',
    ];
  });
  // The mark in front makes Excel read Bangla as Bangla.
  return `\ufeff${[head, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n')}\r\n`;
}
