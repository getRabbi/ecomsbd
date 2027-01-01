/**
 * A shop's paid jobs, apart from React so that they can be tested (seller app final, D12):
 * which of the five steps a job is on, the sentence under it and the one thing to do.
 */
import { FILE_FORMATS, type DeliverableView, type HireWithWork } from './hire-deliver.ts';
import { briefText, type HireView } from './hire-work.ts';
import type { WorkHire } from './studio-work.ts';

export const JOB_STEPS = ['offer', 'making', 'review', 'posting', 'pay'] as const;
export type JobStep = (typeof JOB_STEPS)[number];

/** The payment to the creator the shop makes itself; it waits for the shop, or for their "it came". */
export interface Owed {
  kind: 'ADVANCE' | 'FINAL';
  amount_paisa: number;
  state: 'DUE' | 'MARKED';
  due_at: string;
}

/** What the API's list says to a shop; the newer parts are absent on an older API. */
export type SellerHire = WorkHire & {
  owed?: Owed | null;
  kill_fee_bps?: number;
  kill_fee_paisa?: number;
  seller_confirm_due_at?: string | null;
  /** The numbers are counted until then; the last payment comes after it. */
  settles_at?: string | null;
  draft_submitted_at?: string | null;
  counterpart: HireView['counterpart'] & { avatar_url?: string | null };
};

export type JobLine =
  | 'offer' | 'fund' | 'start' | 'advance' | 'advanceSent' | 'draft' | 'draftLate' | 'change' | 'review' | 'post' | 'postLate' | 'postSoon' | 'files' | 'filesIn'
  | 'fix' | 'check' | 'live' | 'count' | 'countTo' | 'pay' | 'payLate' | 'paySent' | 'dispute' | 'done' | 'declined' | 'expired' | 'cancelled';
export type JobDo = 'open' | 'fund' | 'message' | 'watch' | 'check' | 'pay';

export interface JobNow {
  /** The step it is on; 5: all done; `null`: it never became a job, or was called off. */
  at: number | null;
  line: JobLine;
  /** The day in that sentence, when it has one. */
  due: string | null;
  act: JobDo;
  /** The shop has to act: the strong button and "Your turn". */
  mine: boolean;
}

type Stand = Pick<SellerHire, 'state' | 'format' | 'protection' | 'respond_by' | 'fund_by' | 'draft_due_at' | 'review_due_at' | 'publish_due_at' | 'publish_by' | 'deliverable_state' | 'owed' | 'seller_confirm_due_at' | 'settles_at'>;

export function jobNow(hire: Stand, now: number): JobNow {
  const late = (iso: string | null | undefined) => Boolean(iso && Date.parse(iso) < now);
  const wait = (at: number | null, line: JobLine, due: string | null = null, act: JobDo = 'message'): JobNow => ({ at, line, due, act, mine: false });
  const turn = (at: number, line: JobLine, due: string | null, act: JobDo): JobNow => ({ at, line, due, act, mine: true });
  const { owed } = hire;
  // Money the shop owes comes before everything else, also on a job that was called off.
  if (owed?.state === 'DUE') {
    return owed.kind === 'ADVANCE' ? turn(0, 'advance', owed.due_at, 'pay') : turn(4, late(owed.due_at) ? 'payLate' : 'pay', owed.due_at, 'pay');
  }
  switch (hire.state) {
    case 'OFFERED':
      return wait(0, 'offer', hire.respond_by ?? null, 'open');
    case 'ACCEPTED':
      if (hire.protection === 'ESCROW') return turn(0, 'fund', hire.fund_by ?? null, 'fund');
      return owed ? wait(0, 'advanceSent') : wait(1, 'start');
    case 'FUNDED':
    case 'CONFIRMED':
    case 'IN_PROGRESS':
      return wait(1, late(hire.draft_due_at) ? 'draftLate' : 'draft', hire.draft_due_at);
    case 'REVISION_REQUESTED':
      return wait(1, 'change');
    case 'DRAFT_SUBMITTED':
      return turn(2, 'review', hire.review_due_at ?? null, 'watch');
    case 'DRAFT_APPROVED': {
      if (hire.deliverable_state === 'FILES_DELIVERED') return wait(3, 'filesIn', null, 'open');
      const due = hire.publish_due_at ?? hire.publish_by ?? null;
      return wait(3, FILE_FORMATS.includes(hire.format) ? 'files' : !due ? 'postSoon' : late(due) ? 'postLate' : 'post', due);
    }
    case 'PUBLISHED':
      if (hire.deliverable_state === 'FIX_NEEDED') return wait(3, 'fix');
      if (hire.seller_confirm_due_at) return turn(3, 'check', hire.seller_confirm_due_at, 'check');
      return wait(3, 'live', null, 'open');
    case 'MEASURING':
      if (hire.seller_confirm_due_at) return turn(4, 'check', hire.seller_confirm_due_at, 'check');
      // Held money is paid by our partner; a shop that pays itself should know when.
      return hire.settles_at && hire.protection !== 'ESCROW' ? wait(4, 'countTo', hire.settles_at, 'open') : wait(4, 'count', null, 'open');
    case 'DISPUTED':
      return wait(4, 'dispute', null, 'open');
    case 'SETTLED':
    case 'RESOLVED':
      return owed ? wait(4, 'paySent', null, 'open') : wait(5, 'done', null, 'open');
    case 'DECLINED':
      return wait(null, 'declined', null, 'open');
    case 'EXPIRED':
      return wait(null, 'expired', null, 'open');
    default:
      return owed ? wait(4, 'paySent', null, 'open') : wait(null, 'cancelled', null, 'open');
  }
}

/** Running jobs, the shop's turn first and then by the day; what is over by itself. */
export function sortJobs<T extends SellerHire>(jobs: readonly T[], now: number): { running: T[]; finished: T[] } {
  const stand = new Map(jobs.map((job) => [job.id, jobNow(job, now)]));
  const over = (job: T) => {
    const { at } = stand.get(job.id)!;
    return at === null || at === 5;
  };
  const due = (job: T) => Date.parse(stand.get(job.id)!.due ?? '') || Infinity;
  const rank = (job: T) => (stand.get(job.id)!.mine ? 0 : 1);
  return { running: jobs.filter((job) => !over(job)).sort((a, b) => rank(a) - rank(b) || due(a) - due(b)), finished: jobs.filter(over) };
}

// ------------------------------------------------------------ the draft ---

export interface DraftNote {
  id: string;
  round: number;
  at_seconds: number | null;
  body: string;
  side: 'SELLER' | 'CREATOR';
  created_at: string;
}

/**
 * What the shop asked for, one line each; it only helps to remember and blocks nothing (D13).
 * `say.not` words what must not be in it; `say.paid` is the line every paid post needs.
 */
export function askedFor(brief: HireWithWork['brief'], say: { not: (what: string) => string; paid: string | null }): string[] {
  const text = briefText(brief, true);
  const lines = text ? [...text.lines, ...text.dos, ...text.donts.map(say.not)] : [];
  return [...new Set([...lines, ...(say.paid ? [say.paid] : [])])].slice(0, 12);
}

/** The notes of the draft on screen, in the order of the video. */
export function notesOf(notes: readonly DraftNote[], round: number): DraftNote[] {
  return notes.filter((note) => note.round === round).sort((a, b) => (a.at_seconds ?? Infinity) - (b.at_seconds ?? Infinity) || a.created_at.localeCompare(b.created_at));
}

/** The words that go with "Ask for changes": the notes, then what was typed (the API wants 5 letters or more). */
export function changeText(notes: readonly DraftNote[], typed: string, clock: (seconds: number) => string): string {
  const lines = notes.filter((note) => note.side === 'SELLER').map((note) => (note.at_seconds === null ? note.body : `${clock(note.at_seconds)} ${note.body}`));
  return [...lines, typed.trim()].filter(Boolean).join('\n').slice(0, 1000);
}

/** What a shop may do with the draft now: free changes first, then turning it down. */
export function draftChoice(work: Pick<DeliverableView, 'state' | 'revisions_left'>): 'change' | 'refuse' | null {
  if (work.state !== 'IN_REVIEW') return null;
  return work.revisions_left > 0 ? 'change' : 'refuse';
}

/** A draft's link as something a page can play: YouTube's or TikTok's player, or the file itself. */
export function playable(url: string | null): { kind: 'youtube' | 'tiktok'; id: string } | { kind: 'file' } | null {
  if (!url) return null;
  let at: URL;
  try {
    at = new URL(url);
  } catch {
    return null;
  }
  if (at.protocol !== 'https:') return null;
  const host = at.hostname.replace(/^(www|m)\./, '');
  const id = host === 'youtu.be' ? at.pathname.slice(1) : host === 'youtube.com' ? (at.searchParams.get('v') ?? /^\/(?:shorts|embed|live)\/([^/]+)/.exec(at.pathname)?.[1] ?? '') : '';
  if (/^[A-Za-z0-9_-]{11}$/.test(id)) return { kind: 'youtube', id };
  const tiktok = host === 'tiktok.com' ? /\/video\/(\d{8,25})/.exec(at.pathname)?.[1] : undefined;
  if (tiktok) return { kind: 'tiktok', id: tiktok };
  return /\.(mp4|webm|mov)$/i.test(at.pathname) ? { kind: 'file' } : null;
}
