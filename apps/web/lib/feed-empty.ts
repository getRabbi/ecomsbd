/**
 * An empty Opportunities feed (audit, phase 3): what the API says is the reason
 * (`empty_reason` of `GET /discovery/feed`), in words, and one thing to do about it.
 * Self-contained, so `npm test` can load it.
 */
export type FeedView = 'for_you' | 'trending' | 'new' | 'following' | 'search';

/** Another tab of the same page, or an address. */
export interface EmptyGo {
  view?: 'for_you' | 'new';
  href?: string;
  label: string;
}

const PROFILE = { href: '/studio/profile?edit=1', label: 'fe.go.profile' } as const;
const BRANDS = { href: '/studio/brands', label: 'fe.go.brands' } as const;
const GO: Record<string, EmptyGo> = {
  NO_DEALS: BRANDS,
  NOT_FOLLOWING: BRANDS,
  SETUP: PROFILE,
  NO_MATCH: { view: 'new', label: 'fe.go.new' },
  LEVEL: { href: '/studio/level', label: 'fe.go.level' },
  AREA: PROFILE,
  TAKEN: { href: '/studio/work?tab=links', label: 'fe.go.work' },
  HIDDEN: BRANDS,
  FULL: BRANDS,
};
/** The same words for a creator: nothing of it can be taken now. */
const SAME: Record<string, string> = { UNAVAILABLE: 'FULL', OWN: 'NO_DEALS' };

const codeOf = (reason: string | undefined): string | null => {
  const code = reason ? (SAME[reason] ?? reason) : null;
  return code && code in GO ? code : null;
};

export function emptyWords(view: FeedView, reason: string | undefined): { title: string; hint?: string } {
  const code = codeOf(reason);
  if (view === 'search') return { title: 'disc.empty.search', hint: 'fe.search' };
  // An older API, or a reason this build has no words for.
  if (!code) return { title: `disc.empty.${view}` };
  const own = code === 'NO_DEALS' && (view === 'new' || view === 'following') ? `.${view}` : '';
  return { title: `fe.${code}${own}`, hint: `fe.${code}${own}.hint` };
}

export function emptyAction(view: FeedView, reason: string | undefined): EmptyGo {
  const code = codeOf(reason);
  if (view === 'search') return { view: 'for_you', label: 'fe.go.forYou' };
  if (code === 'NO_DEALS' && view === 'new') return { view: 'for_you', label: 'fe.go.forYou' };
  // From "New" the new deals are no way out.
  if (code === 'NO_MATCH' && view === 'new') return PROFILE;
  return code ? GO[code]! : PROFILE;
}
