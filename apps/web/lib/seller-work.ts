/** Work's tabs (Work.dc.html), apart from React so that they can be tested. */
import type { ListingView } from './market.ts';
import type { Counterpart } from './market-deals.ts';

export const SELLER_TABS = ['jobs', 'products', 'requests', 'finished'] as const;
export type SellerTab = (typeof SELLER_TABS)[number];

/** The tab of the address. A shop without paid jobs (D9) works with its products. */
export function sellerTab(value: string | null, jobs: boolean): SellerTab {
  const found = SELLER_TABS.find((tab) => tab === value);
  if (found && (jobs || (found !== 'jobs' && found !== 'finished'))) return found;
  return jobs ? 'jobs' : 'products';
}

/** Few enough left that creators may sell what the shop no longer has. */
export const LOW_STOCK = 5;

export type ProductState = 'on' | 'low' | 'out' | 'paused' | 'draft' | 'review' | 'rejected' | 'ended';

/** One word for a product in the list: a live one that runs out says that first. */
export function productState(item: Pick<ListingView, 'status' | 'results'>): ProductState {
  if (item.status !== 'ACTIVE') return ({ PAUSED: 'paused', DRAFT: 'draft', PENDING_REVIEW: 'review', REJECTED: 'rejected', ENDED: 'ended' } as const)[item.status];
  const left = item.results?.stock ?? null;
  if (left === null || left > LOW_STOCK) return 'on';
  return left > 0 ? 'low' : 'out';
}

/** Live products first, then the ones that need a hand, the ended ones last. */
export function sortProducts<T extends Pick<ListingView, 'status'>>(items: readonly T[]): T[] {
  const order = ['ACTIVE', 'REJECTED', 'PENDING_REVIEW', 'DRAFT', 'PAUSED', 'ENDED'];
  return [...items].sort((a, b) => order.indexOf(a.status) - order.indexOf(b.status));
}

/** What is known about somebody who wants to sell, measured only (D10: the API is silent about a
 * share of a handful of orders): a part without a number is left out. */
export function knownAbout(
  who: Counterpart,
  say: { on: (platform: string) => string; followers: (n: number) => string; views: (n: number) => string; arrive: (pct: number) => string },
): string[] {
  return [
    who.platform ? say.on(who.platform) : '',
    who.followers ? say.followers(who.followers) : '',
    who.median_views ? say.views(who.median_views) : '',
    who.arrive_bps != null ? say.arrive(Math.round(who.arrive_bps / 100)) : '',
  ].filter(Boolean);
}
