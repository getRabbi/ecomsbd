/**
 * V5 Phase M4 in the workstation: weekly statements (DIRECT), fee invoices,
 * the ESCROW wallet and withdrawals, the creator's receive method and
 * disputes (mirrors `backend/app/api/v1/market_money.py`).
 *
 * A seller sees a creator's receive number only on that seller's own unpaid
 * statement (`pay_to`, §3.13); a creator never sees the seller's platform fee.
 */

import type { OnlineOffer } from './online-pay.ts';

export type StatementState = 'OPEN' | 'PAID_MARKED' | 'SETTLED' | 'OVERDUE' | 'DISPUTED';

export interface StatementView {
  id: string;
  period_start: string;
  period_end: string;
  commission_count: number;
  gross_paisa: number;
  credit_paisa: number;
  clawback_paisa: number;
  amount_paisa: number;
  tds_paisa: number;
  state: StatementState;
  trx_ref: string | null;
  marked_at: string | null;
  confirmed_at: string | null;
  settled_reason: string | null;
  due_at: string;
  counterpart?: string;
  /** Seller only. */
  fee_paisa?: number;
  fee_credit_paisa?: number;
}

export interface StatementDetail extends StatementView {
  commissions: { id: string; order_number: string | null; net_to_creator_paisa: number; state: string; fee_paisa?: number }[];
  /** Seller only, while unpaid: where to send the money. */
  pay_to?: Record<string, string> | null;
  open_dispute_id: string | null;
  /** Q-1: the seller's note (how and when they pay), both sides. */
  payout_note?: string | null;
}

/** `GET /v1/market/fee-invoices`. */
export interface FeeInvoices {
  items: FeeInvoice[];
  /** By sending the money and typing the TrxID; missing from an older API (then it is open). */
  manual?: { available: boolean };
  /** Paying on the hosted page (web only). */
  online?: OnlineOffer;
}

export interface FeeInvoice {
  id: string;
  month: string;
  fees_paisa: number;
  credits_paisa: number;
  amount_paisa: number;
  state: 'OPEN' | 'SUBMITTED' | 'PAID';
  issued_at: string;
  due_at: string;
  paid_at: string | null;
}

export interface ReceiveMethod {
  set: boolean;
  kind: 'BKASH' | 'NAGAD' | 'BANK' | null;
  masked: string | null;
}

export interface CreatorBalance {
  available_paisa: number;
  payout_pending_paisa: number;
  owed_paisa: number;
  min_payout_paisa: number;
  /** The withdrawal fee today, on the whole available balance; absent from an older API. */
  payout_fee_bps?: number;
  payout_fee_paisa?: number;
  payout_net_paisa?: number;
}

export interface SellerWallet {
  wallet_paisa: number;
  reserved_paisa: number;
  funding_needed_paisa: number;
  min_wallet_to_publish_paisa: number;
}

export interface MoneySummary {
  statements: Partial<Record<StatementState, { count: number; amount_paisa: number }>>;
  settlement_mode: 'DIRECT' | 'ESCROW';
  disputes_enabled: boolean;
  escrow_enabled: boolean;
  statement_due_days: number;
  /** Creator. */
  balance?: CreatorBalance;
  receive_method?: ReceiveMethod;
  /** Seller. */
  wallet?: SellerWallet;
  fee_invoices_open?: { count: number; amount_paisa: number };
  overdue?: boolean;
}

export interface RailOperation {
  id: string;
  kind: 'DEPOSIT' | 'PAYOUT' | 'REFUND';
  status: 'REQUESTED' | 'PROCESSING' | 'SUCCEEDED' | 'FAILED';
  amount_paisa: number;
  /** A withdrawal's fee and what is sent; 0 and the whole amount for the rest. */
  fee_paisa?: number;
  net_paisa?: number;
  redirect_url: string | null;
  failure_reason: string | null;
  created_at: string;
}

export type DisputeKind =
  | 'ATTRIBUTION' | 'COMMISSION_AMOUNT' | 'NON_PAYMENT' | 'CONTENT_BREACH' | 'FRAUD'
  // V6 WP-H3.5: disputes about a hire's post (opened from the hire).
  | 'DELIVERABLE_QUALITY' | 'NOT_PUBLISHED' | 'REMOVED_EARLY' | 'METRICS';
export type DisputeState = 'OPEN' | 'RESPONDED' | 'IN_MEDIATION' | 'RESOLVED' | 'WITHDRAWN';

export interface DisputeEvent {
  id: string;
  kind: string;
  actor_side: string;
  mine: boolean;
  body: string | null;
  images: string[];
  created_at: string;
}

export interface DisputeView {
  id: string;
  kind: DisputeKind;
  state: DisputeState;
  outcome: 'UPHELD' | 'REJECTED' | 'PARTIAL' | null;
  opened_by_side: 'SELLER' | 'CREATOR';
  mine: boolean;
  commission_id: string | null;
  statement_id: string | null;
  contract_id: string | null;
  summary: string;
  respond_by: string;
  resolution_note: string | null;
  adjustment_direction: string | null;
  adjustment_paisa: number;
  created_at: string;
  events?: DisputeEvent[];
}

/** What a dispute can be about, by who opens it (NON_PAYMENT is the creator's "Not received"). */
export const DISPUTE_KINDS: Record<'commission' | 'contract', DisputeKind[]> = {
  commission: ['ATTRIBUTION', 'COMMISSION_AMOUNT'],
  contract: ['CONTENT_BREACH', 'FRAUD'],
};

/** The seller still has to pay these. */
export function canMarkPaid(state: StatementState): boolean {
  return state === 'OPEN' || state === 'OVERDUE';
}

/** R2 F4: how the seller paid a statement (asked by "Mark as paid"). */
export const PAY_METHODS = ['BKASH', 'NAGAD', 'ROCKET', 'BANK', 'CASH'] as const;
export type PayMethod = (typeof PAY_METHODS)[number];
const PAY_LABEL: Record<PayMethod, string> = { BKASH: 'bKash', NAGAD: 'Nagad', ROCKET: 'Rocket', BANK: 'Bank', CASH: 'Cash' };

/** Payments' tabs: what the seller still pays, and what is done or waiting on the creator. */
export const DUE_STATES: readonly StatementState[] = ['OPEN', 'OVERDUE'];
export const HISTORY_STATES: readonly StatementState[] = ['PAID_MARKED', 'SETTLED', 'DISPUTED'];

/**
 * The statement's TrxID says how it was paid, then the reference: "bKash 8N7A2…".
 * The column holds 40 characters, so the reference is cut to fit.
 */
export function paidRef(method: PayMethod | '', reference: string): string | null {
  const label = PAY_LABEL[method as PayMethod];
  const ref = reference.trim().replace(/\s+/g, ' ');
  const text = [label, ref].filter(Boolean).join(' ').slice(0, 40);
  return text || null;
}

/** What the creator reads and checks: "bKash · TrxID: 8N7A2X" (a bare reference: "TrxID: 8N7A2X"). */
export function paidLine(trxRef: string): string {
  const how = Object.values(PAY_LABEL).find((label) => trxRef === label || trxRef.startsWith(`${label} `));
  const ref = how ? trxRef.slice(how.length + 1) : trxRef;
  return [how, ref ? `TrxID: ${ref}` : null].filter(Boolean).join(' · ');
}

/** The creator can say Received / Not received. */
export function canConfirm(state: StatementState): boolean {
  return state === 'OPEN' || state === 'OVERDUE' || state === 'PAID_MARKED';
}

/** Q-3: the seller says it paid, so the creator must answer: the row opens by itself. */
export function needsAnswer(side: 'seller' | 'creator', state: StatementState): boolean {
  return side === 'creator' && state === 'PAID_MARKED';
}

export function statementTone(state: StatementState): 'good' | 'warn' | 'bad' | 'neutral' {
  if (state === 'SETTLED') return 'good';
  if (state === 'OVERDUE') return 'bad';
  if (state === 'DISPUTED') return 'warn';
  return state === 'PAID_MARKED' ? 'neutral' : 'warn';
}

export function disputeOpen(state: DisputeState): boolean {
  return state === 'OPEN' || state === 'RESPONDED' || state === 'IN_MEDIATION';
}

/** One idempotency key per money action (deposits, refunds, withdrawals). */
export function requestKey(prefix: string, random: () => number = Math.random): string {
  const part = () => Math.floor(random() * 0xffffffff).toString(16).padStart(8, '0');
  return `${prefix}-${part()}${part()}`;
}

/** One withdrawal as the creator is shown it; all its tries share one key. */
export interface Withdrawal {
  key: string;
  amount: number;
  bps: number;
  fee: number;
  net: number;
}

export function withdrawalOf(balance: CreatorBalance, key: string): Withdrawal {
  const fee = balance.payout_fee_paisa ?? 0;
  return { key, amount: balance.available_paisa, bps: balance.payout_fee_bps ?? 0, fee, net: balance.available_paisa - fee };
}

/** The request says what was shown: another fee by now and the API sends nothing. */
export const withdrawalBody = (asked: Withdrawal) => ({ amount_paisa: asked.amount, request_key: asked.key, expected_fee_paisa: asked.fee });

/** The same withdrawal with the sums of a `fee_changed` answer; null for any other answer. */
export function feeChanged(error: unknown, asked: Withdrawal): Withdrawal | null {
  const details = (error as { details?: Record<string, unknown> | null } | null)?.details;
  if (details?.reason !== 'fee_changed') return null;
  const [bps, fee] = [Number(details.fee_bps), Number(details.fee_paisa)];
  return { ...asked, bps, fee, net: asked.amount - fee };
}

/** Taka typed by a person → paisa (whole paisa; `null` when not a positive amount). */
export function takaToPaisa(raw: string): number | null {
  const digits = raw.replace(/[০-৯]/g, (d) => String('০১২৩৪৫৬৭৮৯'.indexOf(d))).replace(/[,\s৳]/g, '');
  if (!/^\d+(\.\d{1,2})?$/.test(digits)) return null;
  const paisa = Math.round(Number(digits) * 100);
  return paisa > 0 ? paisa : null;
}

/** The receive method a seller pays to, as one line. */
export function payToLine(payTo: Record<string, string> | null | undefined): string {
  if (!payTo) return '';
  if (payTo.kind === 'BANK') {
    return [payTo.bank_name, payTo.account_name, payTo.account_number, payTo.branch].filter(Boolean).join(' · ');
  }
  return `${payTo.kind === 'NAGAD' ? 'Nagad' : 'bKash'} ${payTo.number ?? ''}`.trim();
}

// ---------------------------------------------------------------- strings ---

export const moneyEn = {
  'money.creatorsSubtitle': 'Weekly creator statements, the ecomsbd fee and disputes.',
  'money.overview': 'Creator money',
  'money.disputes': 'Disputes',
  'money.mode.DIRECT': 'You pay creators directly (bKash, Nagad or bank) each week.',
  'money.mode.ESCROW': 'Creators are paid from your wallet when the return hold ends.',
  'money.overdue': 'A creator payment or fee is overdue: your deals take no new creators until it is paid.',
  'money.statements': 'Weekly statements',
  'money.statementsEmpty': 'No statements yet. They arrive on Fridays once a commission is released.',
  'money.period': 'Week to {date}',
  'money.due': 'Due {date}',
  'money.amount': 'To pay',
  'money.gross': 'Commissions',
  'money.credit': 'Dispute credit',
  'money.clawback': 'Returned sales taken off',
  'money.fee': 'ecomsbd fee (billed monthly)',
  'money.payTo': 'Pay to',
  'money.shopNote': 'Note from the shop',
  'money.payToMissing': 'The creator has not added a receive number yet. Ask them in the deal chat.',
  'money.trxRef': 'Reference or TrxID',
  'money.payMethod': 'How you paid',
  'money.payMethod.BKASH': 'bKash',
  'money.payMethod.NAGAD': 'Nagad',
  'money.payMethod.ROCKET': 'Rocket',
  'money.payMethod.BANK': 'Bank transfer',
  'money.payMethod.CASH': 'Cash',
  'money.dueTitle': 'Statements to pay',
  'money.dueEmpty': 'Nothing to pay creators right now',
  'money.historyTitle': 'Paid and settled',
  'money.historyEmpty': 'No paid statements yet',
  'pay.tab.due': 'Due now',
  'pay.tab.history': 'History',
  'pay.tab.fees': 'Fees',
  'pay.tab.disputes': 'Disputes',
  'money.markPaid': 'Mark paid',
  'money.markReceived': 'Received',
  'money.notReceived': 'Not received',
  'money.notReceivedWhy': 'What happened? (the seller sees this)',
  'money.orders': 'Orders',
  'money.state.OPEN': 'To pay',
  'money.state.PAID_MARKED': 'Marked paid',
  'money.state.SETTLED': 'Settled',
  'money.state.OVERDUE': 'Overdue',
  'money.state.DISPUTED': 'Disputed',
  'money.settled.AUTO_CONFIRMED': 'Confirmed after 7 days',
  'money.settled.NOTHING_DUE': 'Nothing to pay (returns took it off)',
  'money.fees': 'ecomsbd fee invoices',
  'money.feesEmpty': 'No fee invoices. The fee is billed monthly on commissions you paid.',
  'money.fee.month': 'Fee for {month}',
  'money.fee.state.OPEN': 'Unpaid',
  'money.fee.state.SUBMITTED': 'TrxID being checked',
  'money.fee.state.PAID': 'Paid',
  'money.fee.pay': 'Pay with bKash / Nagad',
  'money.fee.method': 'Method',
  'money.fee.payer': 'Your bKash/Nagad number',
  'money.fee.trx': 'TrxID',
  'money.fee.send': 'Send TrxID',
  'money.wallet': 'Creator wallet',
  'money.wallet.balance': 'Free to use: {amount}',
  'money.wallet.reserved': 'Reserved for creators: {amount}',
  'money.wallet.needed': 'Add {amount} to release waiting commissions',
  'money.wallet.amount': 'Amount (৳)',
  'money.wallet.deposit': 'Add money',
  'money.wallet.refund': 'Take money back',
  'money.wallet.history': 'Deposits and refunds',
  'money.op.SUCCEEDED': 'Done',
  'money.op.PROCESSING': 'Waiting for the bank',
  'money.op.REQUESTED': 'Started',
  'money.op.FAILED': 'Failed',
  'money.op.DEPOSIT': 'Deposit',
  'money.op.REFUND': 'Refund',
  'money.op.PAYOUT': 'Withdrawal',
  'money.op.complete': 'Complete the payment',
  'money.receive.title': 'Where you receive money',
  'money.receive.hint': 'Sellers see this number only on their own statements, to pay you.',
  'money.receive.kind': 'Method',
  'money.receive.number': 'Mobile number',
  'money.receive.bank': 'Bank',
  'money.receive.accountName': 'Account name',
  'money.receive.accountNumber': 'Account number',
  'money.receive.branch': 'Branch',
  'money.receive.save': 'Save',
  'money.receive.change': 'Change',
  'money.receive.missing': 'Add where you receive money so sellers can pay you.',
  'money.receive.current': 'Current: {masked}',
  'money.balance.title': 'Your balance',
  'money.balance.available': 'Available: {amount}',
  'money.balance.pending': 'Withdrawal on the way: {amount}',
  'money.balance.owed': 'Owed back from returns: {amount}',
  'money.balance.min': 'Minimum withdrawal {amount}',
  'money.balance.withdraw': 'Withdraw all',
  'money.balance.fee': 'ecomsbd keeps {rate} of a withdrawal, VAT included',
  'money.balance.history': 'Your withdrawals',
  'money.payout.amount': 'Amount',
  'money.payout.fee': 'ecomsbd fee ({rate})',
  'money.payout.net': 'You receive',
  'money.payout.send': 'Withdraw {amount}',
  'money.payout.changed': 'The fee has changed. Check the new amounts and confirm again.',
  'money.payout.split': 'fee {fee}, you receive {net}',
  'money.creator.statements': 'Payments from sellers',
  'money.creator.statementsEmpty': 'No statements yet. Sellers pay each Friday once the return hold ends.',
  'dispute.title': 'Disputes',
  'dispute.subtitle': 'Disagree about an order, an amount or a payment? Both sides answer within 72 hours; then ecomsbd decides.',
  'dispute.empty': 'No disputes.',
  'dispute.off': 'Disputes are not open yet.',
  'dispute.open': 'Open a dispute',
  'dispute.openShort': 'Dispute',
  'dispute.about': 'About',
  'dispute.summary': 'What is wrong?',
  'dispute.send': 'Send',
  'dispute.kind.ATTRIBUTION': 'Who the order counts for',
  'dispute.kind.COMMISSION_AMOUNT': 'The commission amount',
  'dispute.kind.NON_PAYMENT': 'A payment did not arrive',
  'dispute.kind.CONTENT_BREACH': 'Content against the deal',
  'dispute.kind.FRAUD': 'Fraud',
  'dispute.kind.DELIVERABLE_QUALITY': 'The post is not as agreed',
  'dispute.kind.NOT_PUBLISHED': 'The post never went live',
  'dispute.kind.REMOVED_EARLY': 'The post came down early',
  'dispute.kind.METRICS': 'The views or results',
  'dispute.state.OPEN': 'Waiting for an answer',
  'dispute.state.RESPONDED': 'Answered',
  'dispute.state.IN_MEDIATION': 'ecomsbd is reviewing',
  'dispute.state.RESOLVED': 'Decided',
  'dispute.state.WITHDRAWN': 'Withdrawn',
  'dispute.outcome.UPHELD': 'Upheld',
  'dispute.outcome.REJECTED': 'Not upheld',
  'dispute.outcome.PARTIAL': 'Partly upheld',
  'dispute.respondBy': 'Answer by {date}',
  'dispute.answer': 'Answer',
  'dispute.withdraw': 'Withdraw',
  'dispute.escalate': 'Ask ecomsbd to decide',
  'dispute.evidence': 'Add a picture',
  'dispute.side.SELLER': 'Seller',
  'dispute.side.CREATOR': 'Creator',
  'dispute.side.SUPPORT': 'ecomsbd',
  'dispute.side.SYSTEM': 'ecomsbd',
  'dispute.you': 'You',
  'dispute.frozen': 'The money involved is on hold until the dispute ends.',
  'dispute.adjustment': 'Adjustment: {amount}',
  'dispute.limit': 'You can open 3 disputes in 30 days.',
} as const;

export type MoneyKey = keyof typeof moneyEn;

export const moneyBn: Record<MoneyKey, string> = {
  'money.creatorsSubtitle': 'ক্রিয়েটরদের সাপ্তাহিক স্টেটমেন্ট, মার্কেটপ্লেস ফি ও অভিযোগ।',
  'money.overview': 'ক্রিয়েটরের টাকা',
  'money.disputes': 'অভিযোগ',
  'money.mode.DIRECT': 'প্রতি সপ্তাহে আপনি নিজে ক্রিয়েটরদের টাকা দেন (বিকাশ, নগদ বা ব্যাংক)।',
  'money.mode.ESCROW': 'রিটার্ন হোল্ড শেষ হলে আপনার ওয়ালেট থেকে ক্রিয়েটরদের টাকা দেওয়া হয়।',
  'money.overdue': 'একটি ক্রিয়েটর পেমেন্ট বা ফি বাকি: পরিশোধ না হওয়া পর্যন্ত নতুন ক্রিয়েটর যোগ হবে না।',
  'money.statements': 'সাপ্তাহিক স্টেটমেন্ট',
  'money.statementsEmpty': 'এখনো কোনো স্টেটমেন্ট নেই। কমিশন release হলে শুক্রবারে আসবে।',
  'money.period': '{date} পর্যন্ত সপ্তাহ',
  'money.due': '{date}-এর মধ্যে',
  'money.amount': 'দিতে হবে',
  'money.gross': 'কমিশন',
  'money.credit': 'অভিযোগের ক্রেডিট',
  'money.clawback': 'ফেরত বিক্রির টাকা বাদ',
  'money.fee': 'ecomsbd ফি (মাসে একবার বিল)',
  'money.payTo': 'যেখানে পাঠাবেন',
  'money.shopNote': 'শপের নোট',
  'money.payToMissing': 'ক্রিয়েটর এখনো টাকা নেওয়ার নম্বর দেননি। ডিল চ্যাটে জিজ্ঞেস করুন।',
  'money.trxRef': 'রেফারেন্স বা TrxID',
  'money.payMethod': 'কীভাবে দিয়েছেন',
  'money.payMethod.BKASH': 'বিকাশ',
  'money.payMethod.NAGAD': 'নগদ',
  'money.payMethod.ROCKET': 'রকেট',
  'money.payMethod.BANK': 'ব্যাংক ট্রান্সফার',
  'money.payMethod.CASH': 'নগদ টাকা (ক্যাশ)',
  'money.dueTitle': 'যে স্টেটমেন্টের টাকা দিতে হবে',
  'money.dueEmpty': 'এখন ক্রিয়েটরদের কিছু দিতে হবে না',
  'money.historyTitle': 'দেওয়া ও মিটে যাওয়া',
  'money.historyEmpty': 'এখনো কোনো স্টেটমেন্ট দেওয়া হয়নি',
  'pay.tab.due': 'এখন দিতে হবে',
  'pay.tab.history': 'ইতিহাস',
  'pay.tab.fees': 'ফি',
  'pay.tab.disputes': 'বিরোধ',
  'money.markPaid': 'পেমেন্ট দিয়েছি',
  'money.markReceived': 'পেয়েছি',
  'money.notReceived': 'পাইনি',
  'money.notReceivedWhy': 'কী হয়েছে? (সেলার এটি দেখবেন)',
  'money.orders': 'অর্ডার',
  'money.state.OPEN': 'দিতে হবে',
  'money.state.PAID_MARKED': 'দেওয়া হয়েছে বলা হয়েছে',
  'money.state.SETTLED': 'মিটে গেছে',
  'money.state.OVERDUE': 'সময় পার',
  'money.state.DISPUTED': 'অভিযোগ চলছে',
  'money.settled.AUTO_CONFIRMED': '৭ দিন পর নিজে থেকে নিশ্চিত',
  'money.settled.NOTHING_DUE': 'দেওয়ার কিছু নেই (ফেরত বিক্রিতে কাটা গেছে)',
  'money.fees': 'ecomsbd ফি ইনভয়েস',
  'money.feesEmpty': 'কোনো ফি ইনভয়েস নেই। পরিশোধ করা কমিশনের উপর মাসে একবার ফি বিল হয়।',
  'money.fee.month': '{month}-এর ফি',
  'money.fee.state.OPEN': 'বাকি',
  'money.fee.state.SUBMITTED': 'TrxID যাচাই হচ্ছে',
  'money.fee.state.PAID': 'পরিশোধিত',
  'money.fee.pay': 'বিকাশ / নগদে দিন',
  'money.fee.method': 'মাধ্যম',
  'money.fee.payer': 'আপনার বিকাশ/নগদ নম্বর',
  'money.fee.trx': 'TrxID',
  'money.fee.send': 'TrxID পাঠান',
  'money.wallet': 'ক্রিয়েটর ওয়ালেট',
  'money.wallet.balance': 'ব্যবহারযোগ্য: {amount}',
  'money.wallet.reserved': 'ক্রিয়েটরদের জন্য রাখা: {amount}',
  'money.wallet.needed': 'অপেক্ষমাণ কমিশন release করতে {amount} যোগ করুন',
  'money.wallet.amount': 'পরিমাণ (৳)',
  'money.wallet.deposit': 'টাকা যোগ করুন',
  'money.wallet.refund': 'টাকা ফেরত নিন',
  'money.wallet.history': 'জমা ও ফেরত',
  'money.op.SUCCEEDED': 'সম্পন্ন',
  'money.op.PROCESSING': 'ব্যাংকের অপেক্ষায়',
  'money.op.REQUESTED': 'শুরু হয়েছে',
  'money.op.FAILED': 'হয়নি',
  'money.op.DEPOSIT': 'জমা',
  'money.op.REFUND': 'ফেরত',
  'money.op.PAYOUT': 'উত্তোলন',
  'money.op.complete': 'পেমেন্ট শেষ করুন',
  'money.receive.title': 'যেখানে টাকা নেবেন',
  'money.receive.hint': 'সেলাররা শুধু নিজেদের স্টেটমেন্টে এই নম্বর দেখবেন, আপনাকে টাকা দিতে।',
  'money.receive.kind': 'মাধ্যম',
  'money.receive.number': 'মোবাইল নম্বর',
  'money.receive.bank': 'ব্যাংক',
  'money.receive.accountName': 'অ্যাকাউন্টের নাম',
  'money.receive.accountNumber': 'অ্যাকাউন্ট নম্বর',
  'money.receive.branch': 'শাখা',
  'money.receive.save': 'সেভ করুন',
  'money.receive.change': 'বদলান',
  'money.receive.missing': 'সেলাররা যেন টাকা দিতে পারেন, টাকা নেওয়ার নম্বর দিন।',
  'money.receive.current': 'বর্তমান: {masked}',
  'money.balance.title': 'আপনার ব্যালেন্স',
  'money.balance.available': 'তোলা যাবে: {amount}',
  'money.balance.pending': 'উত্তোলন পথে: {amount}',
  'money.balance.owed': 'ফেরত বিক্রির জন্য পাওনা: {amount}',
  'money.balance.min': 'সর্বনিম্ন উত্তোলন {amount}',
  'money.balance.withdraw': 'সব তুলুন',
  'money.balance.fee': 'টাকা তোলার সময় ecomsbd {rate} ফি কাটে, ভ্যাট সহ',
  'money.balance.history': 'আপনার উত্তোলন',
  'money.payout.amount': 'পরিমাণ',
  'money.payout.fee': 'ecomsbd ফি ({rate})',
  'money.payout.net': 'আপনি পাবেন',
  'money.payout.send': '{amount} তুলুন',
  'money.payout.changed': 'ফি বদলেছে। নতুন হিসাব দেখে আবার নিশ্চিত করুন।',
  'money.payout.split': 'ফি {fee}, আপনি পাবেন {net}',
  'money.creator.statements': 'সেলারদের পেমেন্ট',
  'money.creator.statementsEmpty': 'এখনো স্টেটমেন্ট নেই। রিটার্ন হোল্ড শেষ হলে সেলাররা প্রতি শুক্রবার টাকা দেন।',
  'dispute.title': 'অভিযোগ',
  'dispute.subtitle': 'অর্ডার, টাকার পরিমাণ বা পেমেন্ট নিয়ে আপত্তি? ৭২ ঘণ্টার মধ্যে দুই পক্ষ উত্তর দেবে; তারপর ecomsbd সিদ্ধান্ত দেবে।',
  'dispute.empty': 'কোনো অভিযোগ নেই।',
  'dispute.off': 'অভিযোগ এখনো চালু হয়নি।',
  'dispute.open': 'অভিযোগ করুন',
  'dispute.openShort': 'অভিযোগ',
  'dispute.about': 'বিষয়',
  'dispute.summary': 'সমস্যা কী?',
  'dispute.send': 'পাঠান',
  'dispute.kind.ATTRIBUTION': 'অর্ডারটি কার নামে',
  'dispute.kind.COMMISSION_AMOUNT': 'কমিশনের পরিমাণ',
  'dispute.kind.NON_PAYMENT': 'টাকা আসেনি',
  'dispute.kind.CONTENT_BREACH': 'ডিলের নিয়ম ভাঙা কনটেন্ট',
  'dispute.kind.FRAUD': 'প্রতারণা',
  'dispute.kind.DELIVERABLE_QUALITY': 'পোস্ট কথামতো হয়নি',
  'dispute.kind.NOT_PUBLISHED': 'পোস্ট লাইভ হয়নি',
  'dispute.kind.REMOVED_EARLY': 'পোস্ট আগেই সরানো হয়েছে',
  'dispute.kind.METRICS': 'ভিউ বা ফলাফল',
  'dispute.state.OPEN': 'উত্তরের অপেক্ষায়',
  'dispute.state.RESPONDED': 'উত্তর এসেছে',
  'dispute.state.IN_MEDIATION': 'ecomsbd দেখছে',
  'dispute.state.RESOLVED': 'সিদ্ধান্ত হয়েছে',
  'dispute.state.WITHDRAWN': 'তুলে নেওয়া হয়েছে',
  'dispute.outcome.UPHELD': 'গ্রহণ করা হয়েছে',
  'dispute.outcome.REJECTED': 'গ্রহণ করা হয়নি',
  'dispute.outcome.PARTIAL': 'আংশিক গ্রহণ',
  'dispute.respondBy': '{date}-এর মধ্যে উত্তর দিন',
  'dispute.answer': 'উত্তর দিন',
  'dispute.withdraw': 'তুলে নিন',
  'dispute.escalate': 'ecomsbd-কে সিদ্ধান্ত দিতে বলুন',
  'dispute.evidence': 'ছবি যোগ করুন',
  'dispute.side.SELLER': 'সেলার',
  'dispute.side.CREATOR': 'ক্রিয়েটর',
  'dispute.side.SUPPORT': 'ecomsbd',
  'dispute.side.SYSTEM': 'ecomsbd',
  'dispute.you': 'আপনি',
  'dispute.frozen': 'অভিযোগ শেষ না হওয়া পর্যন্ত সংশ্লিষ্ট টাকা আটকে থাকবে।',
  'dispute.adjustment': 'সমন্বয়: {amount}',
  'dispute.limit': '৩০ দিনে ৩টি অভিযোগ করা যায়।',
};
