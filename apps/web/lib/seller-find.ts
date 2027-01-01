import { EXPLORE_SORTS, exploreQuery, NO_FILTERS, type ExploreFilters } from './hire-explore.ts';

/**
 * "Find creators" (seller app final, S4): what the address says. The goal comes first (D8)
 * and decides which price a card shows; with paid jobs off there is one goal and no price
 * of a paid job anywhere (D9).
 */

export const SELL = 'sell';
/** The paid goals of the design, by format. Another format picked in the filters is a goal too. */
export const PAID_GOALS = ['SHORT_VIDEO', 'DEDICATED_VIDEO', 'LIVE_SELLING', 'UGC_ASSET'] as const;

export const FIND_TABS = ['you', 'working', 'saved', 'new'] as const;
export type FindTab = (typeof FIND_TABS)[number];

export interface Find {
  goal: string;
  tab: FindTab;
  filters: ExploreFilters;
  /** Only creators the shop follows. */
  following: boolean;
  /** The shortlist open under "Saved"; empty: all of them. */
  list: string;
  compare: string[];
}

/** Links from before: Search all and For you are one list now, Shortlists is "Saved". */
const OLD_TABS: Record<string, FindTab> = { shortlists: 'saved' };

const paidGoal = (value: string) => /^[A-Z_]{3,24}$/.test(value);

/** Orders by price say something only while a price is on the cards. */
export function sortsFor(goal: string): readonly string[] {
  return goal === SELL ? EXPLORE_SORTS.filter((sort) => sort !== 'lowest_price' && sort !== 'best_value') : EXPLORE_SORTS;
}

export function readFind(params: { get: (key: string) => string | null }, hiring: boolean): Find {
  const get = (key: string) => params.get(key) ?? '';
  const tab = get('tab');
  const wanted = get('goal') || get('format');
  const goal = hiring && paidGoal(wanted) ? wanted : SELL;
  const sort = get('sort');
  return {
    goal,
    tab: (FIND_TABS as readonly string[]).includes(tab) ? (tab as FindTab) : (OLD_TABS[tab] ?? 'you'),
    following: tab === 'following' || get('following') === '1',
    list: get('list'),
    compare: [...new Set(get('compare').split(',').filter(Boolean))].slice(0, 4),
    filters: {
      ...NO_FILTERS,
      q: get('q'),
      platform: get('platform'),
      niche: get('niche'),
      verified: get('verified') === '1',
      available: get('available') === '1',
      min_followers: get('min_followers'),
      min_median_views: get('min_median_views'),
      max_price: goal === SELL ? '' : get('max_price'),
      format: goal === SELL ? '' : goal,
      sort: sortsFor(goal).includes(sort) ? sort : NO_FILTERS.sort,
    },
  };
}

/** The filters as changes of the address; what is at its default leaves it. The goal has its own key. */
export function addressOf(filters: Partial<ExploreFilters>): Record<string, string | null> {
  const out: Record<string, string | null> = {};
  for (const [key, value] of Object.entries(filters) as [keyof ExploreFilters, string | boolean][]) {
    if (key === 'format') continue;
    out[key] = value === NO_FILTERS[key] ? null : value === true ? '1' : String(value).trim() || null;
  }
  return out;
}

/** How many filters are on: the niche has its chip and the goal its tile. */
export function filtersOn(find: Find): number {
  const { filters } = find;
  return (['q', 'platform', 'verified', 'available', 'min_followers', 'min_median_views', 'max_price'] as const).filter((key) => filters[key] !== NO_FILTERS[key]).length + Number(find.following);
}

/** The search of one tab. */
export function findPath(find: Find, offset = 0): string {
  const query = new URLSearchParams(exploreQuery(find.filters, offset, find.goal === SELL ? '' : find.goal));
  if (find.tab === 'working') query.set('working', 'true');
  if (find.tab === 'new') query.set('new', 'true');
  if (find.following) query.set('following', 'true');
  return `/creators/explore?${query}`;
}

/** The creators' prices the API is asked to put the fee on: each sum once. */
export const amountsOf = (prices: Record<string, number>[], goal: string): number[] =>
  goal === SELL ? [] : [...new Set(prices.map((of) => of[goal]).filter((paisa): paisa is number => typeof paisa === 'number' && paisa > 0))].sort((a, b) => a - b);

/** A creator's page about one goal. */
export const pageHref = (handle: string, goal: string): string => `/creators/profile?${new URLSearchParams({ handle, goal })}`;
