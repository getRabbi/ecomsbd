import { plainDigits } from './digits.ts';
import type { MoneySummary, PayMethod } from './market-money.ts';
import { paidLine } from './market-money.ts';
import type { SellerKey } from './seller-strings.ts';
import { amountText, csvCell } from './withdraw.ts';

/** Payments to creators as the shop sees them (seller final, S6, D16 to D18). */

/** One payment of `GET /v1/market/seller-payments`: a week's commission or a part of a paid job. */
export interface PayRow {
  kind: 'WEEK' | 'JOB';
  id: string;
  hire_id: string | null;
  /** The job's title and which part of its price this is. */
  title: string | null;
  part: string | null;
  orders: number;
  creator: { name: string; handle: string | null; avatar_url: string | null; pay_to_kind: 'BKASH' | 'NAGAD' | 'BANK' | null; pay_to_masked: string | null };
  gross_paisa: number;
  credit_paisa: number;
  taken_off_paisa: number;
  amount_paisa: number;
  state: 'DUE' | 'SENT' | 'GOT' | 'REFUSED';
  due_at: string;
  days_late: number;
  trx_ref: string | null;
  sent_at: string | null;
  check_until: string | null;
  confirmed_at: string | null;
  auto_confirmed: boolean;
  refused: boolean;
  dispute_id: string | null;
  answer_by: string | null;
  proof_url: string | null;
}

export interface OwedGroup {
  count: number;
  creators: number;
  amount_paisa: number;
  due_at: string | null;
  days_late: number;
  name: string | null;
  handle: string | null;
}

export interface UnpaidBill {
  id: string;
  month: string;
  amount_paisa: number;
  state: 'OPEN' | 'SUBMITTED' | 'PAID';
  due_at: string;
  days_late: number;
}

export interface RunningBill {
  month: string;
  amount_paisa: number;
  comes_at: string;
  due_days: number;
  /** How it adds up; only `GET /market/fee-invoices` says. */
  fees_paisa?: number;
  discount_paisa?: number;
  credits_paisa?: number;
  before_paisa?: number;
}

export interface SellerPayments extends Pick<MoneySummary, 'settlement_mode' | 'disputes_enabled' | 'wallet'> {
  overdue: boolean;
  late: OwedGroup;
  due: OwedGroup;
  paid: { weeks: { start: string; amount_paisa: number }[]; total_paisa: number; month_paisa: number };
  fee_invoice: UnpaidBill | null;
  to_pay: PayRow[];
  problems: PayRow[];
  lately: PayRow[];
  running: RunningBill;
  fee: { bps: number; plan: string };
  next_list_at: string;
}

export const PAY_TABS = ['due', 'sent', 'bills', 'problems'] as const;
export type PayTab = (typeof PAY_TABS)[number];
const OLD_TABS: Record<string, PayTab> = { history: 'sent', fees: 'bills', disputes: 'problems' };

/** The tab of an address; the words of the page before still work. */
export function payTab(raw: string | null): PayTab {
  return PAY_TABS.find((tab) => tab === raw) ?? OLD_TABS[raw ?? ''] ?? 'due';
}

/** The nine states of PayStates.dc.html. `none` and `held` are the page's, the rest one payment's. */
export const PAY_STATES = ['none', 'due', 'late', 'sent', 'got', 'refused', 'nonumber', 'cameback', 'held'] as const;
export type PayState = (typeof PAY_STATES)[number];

export function payState(row: PayRow): Exclude<PayState, 'none' | 'held'> {
  if (row.state === 'GOT') return 'got';
  if (row.state === 'SENT') return 'sent';
  // A job's payment that did not come is to pay again.
  if (row.state === 'REFUSED' || row.refused) return 'refused';
  if (!row.creator.pay_to_kind) return 'nonumber';
  if (row.days_late > 0) return 'late';
  return row.taken_off_paisa > 0 ? 'cameback' : 'due';
}

type Say = (key: SellerKey, vars?: Record<string, string | number>) => string;

export interface PaySay {
  t: Say;
  money: (paisa: number) => string;
  day: (iso: string) => string;
  name: (row: PayRow) => string;
}

/** Whose money this is and what happens next, for one payment. */
export function payWords(row: PayRow, say: PaySay): { state: PayState; title: string; line: string } {
  const { t, money, day } = say;
  const state = payState(row);
  const name = say.name(row);
  const week = row.kind === 'WEEK';
  const due = t('s.pay.on.due', { day: day(row.due_at) });
  const lines: Record<typeof state, string> = {
    due,
    // Only a week's commission stops new creators (`overdue_clause`); a job's payment does not.
    late: `${t('s.pay.late', { n: row.days_late })}. ${week ? t('s.pay.on.lateStops') : ''}`,
    sent: row.check_until ? t('s.pay.on.sent', { name, day: day(row.check_until) }) : t('s.pay.on.sentJob', { name }),
    got: row.confirmed_at ? t(row.auto_confirmed ? 's.pay.on.gotAuto' : 's.pay.on.got', { name, day: day(row.confirmed_at) }) : '',
    refused: week ? (row.answer_by ? t('s.pay.on.refused', { name, day: day(row.answer_by) }) : t('s.pay.on.refusedLater')) : t('s.pay.on.refusedJob', { name }),
    nonumber: `${t('s.pay.on.nonumber', { name })} ${row.days_late > 0 ? `${t('s.pay.late', { n: row.days_late })}.` : due}`,
    cameback: `${due} ${takenOff(row, say)}`,
  };
  return { state, title: t(`s.pay.is.${state === 'late' || state === 'nonumber' || state === 'cameback' ? 'due' : state}`, { name }), line: lines[state].trim() };
}

/** "৳600 minus ৳120 …", or nothing when nothing was taken off. */
export function takenOff(row: Pick<PayRow, 'gross_paisa' | 'credit_paisa' | 'taken_off_paisa'>, { t, money }: Pick<PaySay, 't' | 'money'>): string {
  return row.taken_off_paisa > 0 ? t('s.pay.takenOff', { all: money(row.gross_paisa + row.credit_paisa), off: money(row.taken_off_paisa) }) : '';
}

/** Why new creators cannot join (D18): late weekly payments, a late ecomsbd bill, or both. */
export interface Block {
  rows: PayRow[];
  paisa: number;
  billPaisa: number;
}

/** `without`: as it stands once that payment is marked as sent. */
export function blockedBy(data: Pick<SellerPayments, 'to_pay' | 'fee_invoice'>, without?: string): Block | null {
  const rows = data.to_pay.filter((row) => row.kind === 'WEEK' && row.days_late > 0 && row.id !== without);
  const billPaisa = data.fee_invoice && data.fee_invoice.days_late > 0 ? data.fee_invoice.amount_paisa : 0;
  return rows.length || billPaisa ? { rows, paisa: rows.reduce((sum, row) => sum + row.amount_paisa, 0), billPaisa } : null;
}

export function blockWords(block: Block, say: PaySay): string {
  const { t, money } = say;
  const [first] = block.rows;
  const pay = !first
    ? null
    : block.rows.length === 1
      ? t('s.pay.until.one', { name: say.name(first), sum: money(block.paisa) })
      : t('s.pay.until.many', { n: block.rows.length, sum: money(block.paisa) });
  const bill = block.billPaisa ? t('s.pay.until.bill', { sum: money(block.billPaisa) }) : null;
  return t('s.pay.blocked', { until: pay && bill ? t('s.pay.until.both', { pay, bill }) : (pay ?? bill ?? '') });
}

/** The one to offer after "I sent it": the oldest that can be paid. */
export function nextToPay(rows: readonly PayRow[], paid: string): PayRow | null {
  return rows.find((row) => row.id !== paid && row.creator.pay_to_kind !== null) ?? null;
}

const WALLET = /^[A-Z0-9]{8,12}$/;
const BANK = /^[A-Z0-9][A-Z0-9-]{3,29}$/;

/** What a person typed or pasted: Bangla digits, small letters and spaces are fine. */
export function trxText(method: PayMethod, raw: string): string {
  const text = plainDigits(raw).toUpperCase();
  return method === 'BANK' ? text.replace(/[^A-Z0-9-]/g, '').slice(0, 30) : text.replace(/[^A-Z0-9]/g, '').slice(0, 12);
}

/** Cash has no reference. */
export function trxOk(method: PayMethod, text: string): boolean {
  if (method === 'CASH') return true;
  return (method === 'BANK' ? BANK : WALLET).test(text);
}

export function trxNote(method: PayMethod, text: string): 'hint' | 'ok' | 'wrong' | 'wrongBank' {
  if (!text) return 'hint';
  if (trxOk(method, text)) return 'ok';
  return method === 'BANK' ? 'wrongBank' : 'wrong';
}

/** "01800000412" as it is read out: "01800 000 412". Anything else stays as it is. */
export function phoneText(number: string): string {
  return /^01\d{9}$/.test(number) ? `${number.slice(0, 5)} ${number.slice(5, 8)} ${number.slice(8)}` : number;
}

/** What was paid, for a spreadsheet: plain dates and plain taka. */
export function paymentsCsv(rows: readonly PayRow[], head: string[], words: { what: (row: PayRow) => string; state: (row: PayRow) => string }): string {
  const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString('en-CA', { timeZone: 'Asia/Dhaka' }) : '');
  return csvText(head, rows.map((row) => [day(row.sent_at), row.creator.name, words.what(row), row.trx_ref ? paidLine(row.trx_ref) : '', amountText(row.amount_paisa), words.state(row)]));
}

export function csvText(head: string[], rows: string[][]): string {
  // The mark in front makes Excel read Bangla as Bangla.
  return `\ufeff${[head, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n')}\r\n`;
}
