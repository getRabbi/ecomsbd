/**
 * My work and the chat's header, apart from React so that they can be tested: where a hire
 * stands on its five steps, what is due, the one thing to do, and answers that fit.
 */
import { FILE_FORMATS } from './hire-deliver.ts';
import type { HireView } from './hire-work.ts';

export const WORK_STEPS = ['hired', 'draft', 'check', 'post', 'paid'] as const;
export type WorkStep = (typeof WORK_STEPS)[number];

/** The API's list says a little more than an older one: all optional. */
export type WorkHire = HireView & {
  deliverable_state?: string | null;
  review_due_at?: string | null;
  review_hours?: number;
  publish_due_at?: string | null;
};
type Stand = Pick<WorkHire, 'state' | 'format' | 'deliverable_state' | 'fund_by' | 'draft_due_at' | 'review_due_at' | 'publish_due_at' | 'publish_by' | 'protection' | 'respond_by'>;

const ENDED = ['SETTLED', 'RESOLVED', 'DECLINED', 'EXPIRED', 'CANCELLED'];

/** How many steps are behind; the next one is where it stands (5: all done). `null`: no job (yet, or any more). */
export function workAt(state: string): number | null {
  switch (state) {
    case 'ACCEPTED':
      return 0;
    case 'FUNDED':
    case 'CONFIRMED':
    case 'IN_PROGRESS':
    case 'REVISION_REQUESTED':
      return 1;
    case 'DRAFT_SUBMITTED':
      return 2;
    case 'DRAFT_APPROVED':
      return 3;
    case 'PUBLISHED':
    case 'MEASURING':
    case 'DISPUTED':
      return 4;
    case 'SETTLED':
    case 'RESOLVED':
      return 5;
    default:
      return null;
  }
}

export type WorkLine =
  | 'offer' | 'fund' | 'start' | 'draft' | 'draftLate' | 'change' | 'watching' | 'post' | 'postLate' | 'files' | 'filesDone' | 'fix' | 'live' | 'dispute' | 'done' | 'ended';
export type WorkDo = 'offer' | 'open' | 'draft' | 'seeDraft' | 'post' | 'files' | 'fix';

export interface WorkNow {
  /** The sentence under the steps. */
  line: WorkLine;
  /** The day in that sentence, when it has one. */
  due: string | null;
  /** The one main button; `mine` when the creator has to act, so it is the strong one. */
  act: WorkDo;
  mine: boolean;
}

export function workNow(hire: Stand, now: number): WorkNow {
  const late = (iso: string | null | undefined) => Boolean(iso && Date.parse(iso) < now);
  const files = FILE_FORMATS.includes(hire.format);
  switch (hire.state) {
    case 'OFFERED':
      return { line: 'offer', due: hire.respond_by ?? null, act: 'offer', mine: true };
    case 'ACCEPTED':
      return hire.protection === 'ESCROW' && hire.fund_by
        ? { line: 'fund', due: hire.fund_by, act: 'open', mine: false }
        : { line: 'start', due: null, act: 'open', mine: false };
    case 'FUNDED':
    case 'CONFIRMED':
    case 'IN_PROGRESS':
      return { line: late(hire.draft_due_at) ? 'draftLate' : 'draft', due: hire.draft_due_at, act: 'draft', mine: true };
    case 'REVISION_REQUESTED':
      return { line: 'change', due: null, act: 'draft', mine: true };
    case 'DRAFT_SUBMITTED':
      return { line: 'watching', due: hire.review_due_at ?? null, act: 'seeDraft', mine: false };
    case 'DRAFT_APPROVED': {
      if (files && hire.deliverable_state === 'FILES_DELIVERED') return { line: 'filesDone', due: null, act: 'open', mine: false };
      const due = hire.publish_due_at ?? hire.publish_by ?? null;
      if (files) return { line: 'files', due, act: 'files', mine: true };
      return { line: late(due) ? 'postLate' : 'post', due, act: 'post', mine: true };
    }
    case 'PUBLISHED':
      return hire.deliverable_state === 'FIX_NEEDED' ? { line: 'fix', due: null, act: 'fix', mine: true } : { line: 'live', due: null, act: 'open', mine: false };
    case 'MEASURING':
      return { line: 'live', due: null, act: 'open', mine: false };
    case 'DISPUTED':
      return { line: 'dispute', due: null, act: 'open', mine: false };
    case 'SETTLED':
    case 'RESOLVED':
      return { line: 'done', due: null, act: 'open', mine: false };
    default:
      return { line: 'ended', due: null, act: 'open', mine: false };
  }
}

/** What the money at the right of a job means: agreed, at most (paid by results), or per order. */
export function payHint(hire: Pick<HireView, 'pricing_model' | 'protection'>): 'live' | 'most' | 'order' {
  if (hire.protection === 'COMMISSION_ONLY') return 'order';
  return hire.pricing_model === 'FLAT' ? 'live' : 'most';
}

/** Hires by where they are shown: a new offer, a running job, an ended one. The creator's turn first. */
export function sortHires<T extends WorkHire>(hires: readonly T[], now: number): { offers: T[]; running: T[]; ended: T[] } {
  const rank = (hire: T) => (workNow(hire, now).mine ? 0 : 1);
  const due = (hire: T) => Date.parse(workNow(hire, now).due ?? '') || Infinity;
  return {
    offers: hires.filter((hire) => hire.state === 'OFFERED'),
    running: hires.filter((hire) => hire.state !== 'OFFERED' && !ENDED.includes(hire.state)).sort((a, b) => rank(a) - rank(b) || due(a) - due(b)),
    ended: hires.filter((hire) => ENDED.includes(hire.state)),
  };
}

export const WORK_TABS = ['hires', 'applications', 'offers', 'links', 'finished', 'samples'] as const;
export type WorkTab = (typeof WORK_TABS)[number];

/** The tab of the address. Without paid jobs here, the links are what a creator works on. */
export function workTab(value: string | null, jobs: boolean): WorkTab {
  const found = WORK_TABS.find((tab) => tab === value);
  if (found && (jobs || found !== 'hires')) return found;
  return jobs ? 'hires' : 'links';
}

export type DueDay = 'late' | 'today' | 'tomorrow' | 'on';

/** A day as people say it, by the calendar in Dhaka. */
export function dueDay(iso: string, now: number): DueDay {
  const at = Date.parse(iso);
  const day = (ms: number) => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Dhaka' }).format(new Date(ms));
  if (day(at) === day(now)) return 'today';
  if (at < now) return 'late';
  return day(at) === day(now + 86_400_000) ? 'tomorrow' : 'on';
}

/** Which short answers fit a chat. They only fill the box: nothing is sent before Send. */
export type AnswerSet = 'offer' | 'start' | 'draft' | 'change' | 'check' | 'post' | 'paid' | 'deal' | 'ask';
export const ANSWERS: Record<AnswerSet, number> = { offer: 2, start: 2, draft: 2, change: 2, check: 2, post: 2, paid: 2, deal: 2, ask: 3 };

export function answersFor(state: string | null, contract: boolean): AnswerSet | null {
  if (state === null) return contract ? 'deal' : 'ask';
  if (state === 'OFFERED') return 'offer';
  if (state === 'REVISION_REQUESTED') return 'change';
  const at = workAt(state);
  if (at === null || at === 5) return null;
  return (['start', 'draft', 'check', 'post', 'paid'] as const)[at] ?? null;
}
