/**
 * The first steps after an account exists, without a screen (D25, D26). Self-contained, so
 * `npm test` can load it. The API has the last word on every answer; this is what a person is
 * told before it is asked.
 */

export type HandleState = 'free' | 'format' | 'reserved' | 'taken';

/** The same shape the API asks for (`app/creators/handles.py`): 3 to 24 of a-z, 0-9, `_`, `.`. */
export function handleShaped(handle: string): boolean {
  return /^[a-z0-9_.]{3,24}$/.test(handle) && !/^\.|\.$|\.\./.test(handle);
}

/** What was typed or pasted, as a name: small letters, no `@`, no address in front. */
export function asHandle(typed: string): string {
  return typed.trim().toLowerCase().replace(/^.*ecomsbd\.com\//, '').replace(/^@+/, '').replace(/\s+/g, '.').slice(0, 24);
}

/** A first idea from somebody's own name; empty for a name in Bangla letters. */
export function handleFrom(name: string): string {
  const idea = name
    .normalize('NFKD')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '.')
    .replace(/^\.+|\.+$/g, '')
    .slice(0, 24)
    .replace(/\.+$/, '');
  return idea.length >= 3 ? idea : '';
}

/** Name, topics, channel, viewers: four screens for the five things the API asks for. */
export const SETUP_STEPS = 4;
export type SetupStep = 0 | 1 | 2 | 3;

/** The screen for the API's `next_step`; past the last one when nothing is missing. */
export function setupStep(next: 'HANDLE' | 'NICHES' | 'CHANNELS' | 'DISTRICTS' | 'TERMS' | 'DONE'): SetupStep | null {
  return { HANDLE: 0, NICHES: 1, CHANNELS: 2, DISTRICTS: 3, TERMS: 3, DONE: null }[next] as SetupStep | null;
}

export const TOPICS_MIN = 3;
export const TOPICS_MAX = 8;

/** Picks or drops one; past `max` a new one is not taken. */
export function toggle(list: readonly string[], value: string, max = Infinity): string[] {
  if (list.includes(value)) return list.filter((item) => item !== value);
  return list.length < max ? [...list, value] : [...list];
}

/** The eight cities a viewer count usually names first; the other districts are one tap away. */
export const MAIN_DISTRICTS = ['Dhaka', 'Chattogram', 'Sylhet', 'Khulna', 'Rajshahi', 'Barishal', 'Rangpur', 'Mymensingh'];

/** "12,000", "১২ হাজার" typed as digits in either script. */
export function followerCount(typed: string): number {
  const digits = typed.replace(/[০-৯]/g, (d) => String('০১২৩৪৫৬৭৮৯'.indexOf(d))).replace(/\D/g, '');
  return Math.min(100_000_000, Number(digits) || 0);
}
