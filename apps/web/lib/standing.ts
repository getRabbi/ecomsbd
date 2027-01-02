/**
 * Where a creator's account stands, as four different answers (audit, phase 3). Each used to
 * show a counter of its own on another screen, and they read like one that disagreed:
 *
 * * `start`: the first questions, four steps, once.
 * * `profile`: how full the profile is, 0-100.
 * * `shown`: whether shops meet them in search. A yes or a no; the blue tick is only a part.
 * * `match`: what the product suggestions know of them.
 *
 * The API decides all four (`/network/access`, `/market/creator/profile`); here is the order
 * and where each is done. Self-contained, so `npm test` can load it.
 */
import type { NetworkAccess } from './personas';
import { setupLine, type SetupKey } from './setup-line.ts';
import { setupStep } from './setup.ts';

type NextStep = Parameters<typeof setupStep>[0];

export const SHOWN_HREF = {
  setup: '/studio/setup',
  photo: '/studio/profile?edit=1',
  channel: '/studio/channels',
  blue_tick: '/studio/settings?s=verification',
  // No screen of ours turns the page off, so our team turns it on again.
  public_page: '/ecomsbd-support',
} as const;
export type ShownKey = keyof typeof SHOWN_HREF;

export const MATCH_HREF = {
  photo: '/studio/profile?edit=1',
  bio: '/studio/profile?edit=1',
  niches: '/studio/profile?edit=1',
  districts: '/studio/profile?edit=1',
  channel: '/studio/channels',
  posts: '/studio/work?tab=links',
} as const;
export type MatchKey = keyof typeof MATCH_HREF;
const isMatch = (key: string): key is MatchKey => key in MATCH_HREF;

export interface Meter {
  done: number;
  total: number;
  missing: string[];
}

/** What keeps shops from finding this creator, the first thing to do first. */
export function notShown(access: Pick<NetworkAccess, 'visibility'> | null | undefined): ShownKey[] {
  return (access?.visibility?.missing ?? []).filter((key): key is ShownKey => key in SHOWN_HREF);
}

/** The steps Home's line puts first: what shops cannot find them without. */
export const shownFirst = (access: Pick<NetworkAccess, 'visibility'>): SetupKey[] =>
  notShown(access).filter((key): key is 'photo' | 'channel' | 'blue_tick' => key === 'photo' || key === 'channel' || key === 'blue_tick');

export type StandKey = 'start' | 'profile' | 'shown' | 'match';

export interface Stand {
  key: StandKey;
  done: boolean;
  /** `start`: the step they are at, of four. `profile`: percent. `match`: how many are filled in. */
  n: number;
  of: number;
  missing: string[];
  /** Where the next part of it is done; `null`: nothing to do, or it waits for our team. */
  href: string | null;
}

export function standing(access: NetworkAccess, next: NextStep): Stand[] {
  const at = setupStep(next);
  const rows: Stand[] = [{ key: 'start', done: at === null, n: (at ?? 3) + 1, of: 4, missing: [], href: at === null ? null : '/studio/setup' }];
  if (access.setup) {
    const line = setupLine(access.setup, false, shownFirst(access));
    rows.push({ key: 'profile', done: line.kind === 'complete', n: line.score, of: 100, missing: line.main ? [line.main.key] : [], href: line.main?.href ?? null });
  }
  if (access.visibility) {
    const missing = notShown(access);
    const waits = missing[0] === 'blue_tick' && access.status === 'REQUESTED';
    rows.push({ key: 'shown', done: access.visibility.shown, n: 0, of: 0, missing, href: missing[0] && !waits ? SHOWN_HREF[missing[0]] : null });
  }
  if (access.matching) {
    const first = access.matching.missing.find(isMatch);
    rows.push({ key: 'match', done: access.matching.done >= access.matching.total, n: access.matching.done, of: access.matching.total, missing: access.matching.missing, href: first ? MATCH_HREF[first] : null });
  }
  return rows;
}

/** The one thing to do next: the questions, then being found, then suggestions, then the rest. */
const ORDER: StandKey[] = ['start', 'shown', 'match', 'profile'];
export function nextStand(rows: Stand[]): StandKey | null {
  return ORDER.find((key) => rows.some((row) => row.key === key && !row.done && row.href)) ?? null;
}
