import type { EarningsSummary } from './market-deals.ts';

/**
 * Network-first P5: Studio Home's "Money on its way to you", from the earnings
 * buckets the API already sends: on the way (TRACKED/PENDING), on hold (EARNED),
 * due (RELEASABLE/STATEMENTED: `due` + `available`), paid to you (SETTLED, and what
 * shops paid straight for hires).
 */
export type PipelineKey = 'way' | 'hold' | 'due' | 'paid';

export interface PipelineStep {
  key: PipelineKey;
  amount_paisa: number;
  /** Orders at this step. */
  count: number;
  /** Hires at this step (paid only). */
  hires: number;
  /** For "on hold": days until the next amount is safe from returns. */
  safeInDays: number | null;
  /** A sum of the creator's balance (escrow), not of single orders. */
  held?: true;
}

export const hasMoney = (step: PipelineStep): boolean => (step.held ? step.amount_paisa > 0 : step.count + step.hires > 0);

/** The step a commission stands at (``_BUCKET`` in the API); null when it earns nothing. */
const STEP_OF: Record<string, PipelineKey> = {
  TRACKED: 'way',
  PENDING: 'way',
  EARNED: 'hold',
  RELEASABLE: 'due',
  RELEASED: 'due',
  STATEMENTED: 'due',
  SETTLED: 'paid',
  PAID_OUT: 'paid',
};

export function stepOf(state: string): PipelineKey | null {
  return STEP_OF[state] ?? null;
}

/** `?step=` of the Earnings page. */
export function stepParam(raw: string | null): PipelineKey | null {
  return raw === 'way' || raw === 'hold' || raw === 'due' || raw === 'paid' ? raw : null;
}

/** The step to open first: the money nearest to the creator; null while there is none. */
export function currentStep(steps: PipelineStep[]): PipelineKey | null {
  const order: PipelineKey[] = ['due', 'hold', 'way', 'paid'];
  return order.find((key) => steps.some((step) => step.key === key && hasMoney(step))) ?? null;
}

/**
 * Home's steps. Once money went through a wallet there is a balance: what can be withdrawn and
 * what was, the same sums as on the Earnings page and in the top bar. What other shops owe
 * straight stands beside it, and what they paid is added to what was withdrawn.
 */
export function homeSteps(earnings: EarningsSummary | null, now: Date): PipelineStep[] {
  const steps = pipeline(earnings, now);
  const balance = earnings?.settlement_mode === 'ESCROW' ? earnings.balance : undefined;
  if (!balance) return steps;
  const owed = owedByShops(earnings);
  const withdrawn = balance.paid_total_paisa ?? 0;
  return steps.flatMap((step): PipelineStep[] => {
    const held = { ...step, count: 0, hires: 0, held: true as const };
    if (step.key === 'due') return [{ ...held, amount_paisa: balance.available_paisa }, ...(owed.count ? [{ ...step, ...owed }] : [])];
    if (step.key !== 'paid') return [step];
    const straight = paidByShops(earnings);
    return [straight ? { ...step, amount_paisa: straight + withdrawn } : { ...held, amount_paisa: withdrawn }];
  });
}

/** What shops still have to send themselves (never what waits in the balance). */
export function owedByShops(earnings: EarningsSummary | null): { amount_paisa: number; count: number } {
  return { amount_paisa: earnings?.buckets.due?.amount_paisa ?? 0, count: earnings?.buckets.due?.count ?? 0 };
}

/** What shops sent themselves, for orders and hires. */
export function paidByShops(earnings: EarningsSummary | null): number {
  return (earnings?.paid_by_shops?.amount_paisa ?? 0) + (earnings?.hires_paid?.amount_paisa ?? 0);
}

export function pipeline(earnings: EarningsSummary | null, now: Date): PipelineStep[] {
  const b = earnings?.buckets ?? {};
  const amount = (...keys: (keyof EarningsSummary['buckets'])[]) => keys.reduce((sum, key) => sum + (b[key]?.amount_paisa ?? 0), 0);
  const orders = (...keys: (keyof EarningsSummary['buckets'])[]) => keys.reduce((sum, key) => sum + (b[key]?.count ?? 0), 0);
  const next = (earnings?.next_releases ?? [])
    .map((row) => new Date(row.hold_until).getTime())
    .filter((time) => Number.isFinite(time) && time > now.getTime())
    .sort((a, c) => a - c)[0];
  const safeInDays = next === undefined ? null : Math.max(1, Math.ceil((next - now.getTime()) / 86_400_000));
  return [
    { key: 'way', amount_paisa: amount('tracked', 'pending'), count: orders('tracked', 'pending'), hires: 0, safeInDays: null },
    { key: 'hold', amount_paisa: amount('on_hold'), count: orders('on_hold'), hires: 0, safeInDays },
    { key: 'due', amount_paisa: amount('due', 'available'), count: orders('due', 'available'), hires: 0, safeInDays: null },
    {
      key: 'paid',
      amount_paisa: amount('paid') + (earnings?.hires_paid?.amount_paisa ?? 0),
      count: orders('paid'),
      hires: earnings?.hires_paid?.count ?? 0,
      safeInDays: null,
    },
  ];
}

/** "Due", taken apart while shops pay straight: what waits for the next weekly list, and what is on one. */
export function splitDue(earnings: EarningsSummary | null, due: PipelineStep | undefined): { ready: { amount_paisa: number; count: number } | null; listed: { amount_paisa: number; count: number } } {
  const all = { amount_paisa: due?.amount_paisa ?? 0, count: due?.count ?? 0 };
  const ready = earnings?.settlement_mode === 'ESCROW' ? undefined : earnings?.eligible;
  if (!ready) return { ready: null, listed: all };
  return { ready, listed: { amount_paisa: all.amount_paisa - ready.amount_paisa, count: all.count - ready.count } };
}

/** `GET /market/creator/counts`: what waits for the creator, and what their links brought. */
export interface CreatorCounts {
  orders_week: number;
  unread: number;
  unread_from: string | null;
  invites: number;
  contracts: number;
  hires: number;
  offers: number;
  drafts: number;
  draft_title: string | null;
  draft_due_at: string | null;
  statements: number;
  milestones: number;
}

export type JobKey = 'draft' | 'offer' | 'message' | 'statement' | 'milestone' | 'invite' | 'review';

export interface Job {
  key: JobKey;
  count: number;
  href: string;
}

/** "Waiting for you": what a shop waits for first, then money, then the rest. */
export function openJobs(counts: CreatorCounts | null, toReview: number | undefined): Job[] {
  const jobs: Job[] = [
    { key: 'draft', count: counts?.drafts ?? 0, href: '/studio/work' },
    { key: 'offer', count: counts?.offers ?? 0, href: '/studio/work?tab=offers' },
    { key: 'message', count: counts?.unread ?? 0, href: '/studio/inbox' },
    { key: 'statement', count: counts?.statements ?? 0, href: '/studio/earnings?tab=statements' },
    { key: 'milestone', count: counts?.milestones ?? 0, href: '/studio/work' },
    { key: 'invite', count: counts?.invites ?? 0, href: '/studio/work?tab=offers' },
    { key: 'review', count: toReview ?? 0, href: '/studio/reviews' },
  ];
  return jobs.filter((job) => job.count > 0);
}

/** When a draft is due, by the calendar in Dhaka. */
export function draftDue(dueAt: string | null, now: Date): 'late' | 'today' | 'tomorrow' | 'on' | 'open' {
  if (!dueAt) return 'open';
  const due = new Date(dueAt);
  if (due.getTime() < now.getTime()) return 'late';
  const day = (date: Date) => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Dhaka' }).format(date);
  if (day(due) === day(now)) return 'today';
  return day(due) === day(new Date(now.getTime() + 86_400_000)) ? 'tomorrow' : 'on';
}

export type Parcel = 'delivered' | 'courier' | 'returned' | 'cancelled' | 'lost' | 'waiting';

/** Where an order's parcel is, in the groups of the API's own numbers (`market/analytics.py`). */
export function parcelOf(status: string | null): Parcel {
  switch (status) {
    case null:
    case 'BOOKING':
    case 'BOOKING_UNKNOWN':
    case 'BOOKED':
      return 'waiting';
    case 'DELIVERED':
    case 'PARTIAL_DELIVERED':
      return 'delivered';
    case 'RETURN_REQUESTED':
    case 'RETURNING':
    case 'RETURNED':
      return 'returned';
    case 'CANCELLED':
      return 'cancelled';
    case 'LOST':
    case 'DAMAGED':
    case 'FAILED':
      return 'lost';
    default:
      return 'courier';
  }
}

export type EarnTab = 'overview' | 'withdrawals' | 'links' | 'statements' | 'claims';
const EARN_TABS: EarnTab[] = ['overview', 'withdrawals', 'links', 'statements', 'claims'];

/** The Earnings tab an address asks for. Old links with only `?step=` mean the orders. */
export function earnTab(params: { get(name: string): string | null }): EarnTab {
  const raw = params.get('tab') as EarnTab | null;
  if (raw && EARN_TABS.includes(raw)) return raw;
  if (stepParam(params.get('step'))) return 'links';
  return params.get('commission') ? 'claims' : 'overview';
}
