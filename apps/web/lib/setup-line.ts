/**
 * Home's one line about the creator's own account (D13, D14): how far it is, the next thing
 * to do, up to three small ones after it. The API counts the points and knows each step.
 */
export type SetupKey =
  | 'basics'
  | 'channel'
  | 'payout_method'
  | 'blue_tick'
  | 'photo'
  | 'name'
  | 'bio'
  | 'rate_card'
  | 'intro_video'
  | 'videos'
  | 'media_kit';

export interface SetupStep {
  key: SetupKey;
  gain: number;
  done: boolean;
  href: string;
  /** Cannot be done yet: the blue tick before its list is complete, or while staff look. */
  locked: boolean;
  waiting: boolean;
}

export interface Setup {
  score: number;
  steps: SetupStep[];
}

/** What the line needs to know of a step; the shop's own steps have it too (`shop-setup.ts`). */
type OpenStep = Pick<SetupStep, 'locked' | 'waiting'>;

export interface SetupLine<S extends OpenStep = SetupStep> {
  kind: 'todo' | 'waiting' | 'complete';
  score: number;
  left: number;
  main: S | null;
  small: S[];
}

export const HIDE_DAYS = 7;
const SMALL = 3;

/** The questions of a new Studio (handle, topics, areas, terms): asked on Profile, no points. */
const BASICS: SetupStep = { key: 'basics', gain: 0, done: false, href: '/studio/setup', locked: false, waiting: false };

/**
 * `basics`: some of those are still open. Without them no product is suggested, so they lead.
 * `first`: the steps shops cannot find the creator without (`lib/standing.ts`); they come next.
 */
export function setupLine(setup: Setup, basics = false, first: readonly SetupKey[] = []): SetupLine {
  const rank = (step: SetupStep) => (first.includes(step.key) ? first.indexOf(step.key) : first.length);
  const open = setup.steps.filter((step) => !step.done).sort((a, b) => rank(a) - rank(b));
  return lineOf(setup.score, [...(basics ? [BASICS] : []), ...open]);
}

/** `open`: the steps that are not done, in the order they are asked for. */
export function lineOf<S extends OpenStep>(score: number, open: S[]): SetupLine<S> {
  const doable = open.filter((step) => !step.locked);
  const [main = null, ...rest] = doable;
  // The blue tick is named among the next ones even while it is locked: it says what for.
  const next = open.filter((step) => step !== main && !step.waiting && (rest.includes(step) || step.locked));
  const kind = open.length === 0 ? 'complete' : main ? 'todo' : 'waiting';
  return { kind, score: Math.min(100, Math.max(0, score)), left: open.length, main, small: next.slice(0, SMALL) };
}

/** What is kept on this device: until when the line stays away, or that "complete" was said. */
export const setupPref = (tenantId: string): string => `ecomsbd.setup.${tenantId}`;
export const hideUntil = (now: number): string => String(now + HIDE_DAYS * 86_400_000);
export const SAID = 'said';

/**
 * Whether to show it. Hidden for 7 days by its ×, back at once when the account needs a
 * change; "complete" is said once and then never again.
 */
export function showSetup(line: Pick<SetupLine, 'kind'>, pref: string | null, needsChange: boolean, now: number): boolean {
  if (needsChange) return true;
  if (line.kind === 'complete') return pref !== SAID;
  const until = Number(pref);
  return !(pref && Number.isFinite(until) && until > now);
}

/** One line of Profile's list. `about`: name, photo and bio together, once all three are there. */
export interface ScoreRow extends Omit<SetupStep, 'key'> {
  key: SetupKey | 'about';
}
const ABOUT: SetupKey[] = ['name', 'photo', 'bio'];

/** Every step for the Profile page: what is left first, then what is done (D12). */
export function scoreRows(setup: Setup, basics = false): ScoreRow[] {
  const open = [...(basics ? [BASICS] : []), ...setup.steps.filter((step) => !step.done)];
  const done = setup.steps.filter((step) => step.done);
  const about = done.filter((step) => ABOUT.includes(step.key));
  const together = about.length === ABOUT.length && about[0];
  return [
    ...open,
    ...(together ? [{ ...together, key: 'about' as const, gain: about.reduce((sum, step) => sum + step.gain, 0) }] : about),
    ...done.filter((step) => !about.includes(step)),
  ];
}
