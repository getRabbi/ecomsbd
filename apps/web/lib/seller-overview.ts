/**
 * Network-first P4: Seller Home's "How creators are doing for you"
 * (`GET /market/seller/overview?days=7|30`) and "Needs you today", as pure
 * helpers so the numbers are tested without a browser.
 */
export interface OverviewPeriod {
  orders: number;
  delivered: number;
  delivery_rate_bps: number | null;
  commission_paisa: number;
}

export interface TeamMember {
  creator_tenant_id: string;
  name: string;
  handle: string | null;
  orders: number;
  delivered: number;
  earned_paisa: number;
}

export interface SellerOverview {
  days: 7 | 30;
  current: OverviewPeriod;
  previous: OverviewPeriod;
  to_pay_paisa: number;
  series: { start: string; orders: number; delivered: number }[];
  best: TeamMember | null;
  team: TeamMember[];
  team_size: number;
}

/** `GET /market/seller/counts`: Home's numbers in one read (0 where the role may not open the list). */
export interface HomeCounts {
  to_ship: number;
  to_check: number;
  requests: number;
  unread: number;
  couriers: number;
  contracts: number;
  /** Different creators with a contract that has not ended. */
  creators: number;
  hires: number;
  /** Listings in any state, and invites that wait for an answer (absent from an older API). */
  listings?: number;
  invites?: number;
}

/** Change against the previous period, in whole percent; null when there is nothing to compare with. */
export function change(now: number, before: number): number | null {
  if (before <= 0) return null;
  return Math.round(((now - before) / before) * 100);
}

/** Bar heights in percent of the tallest bar (an empty period draws flat bars). */
export function barHeights(series: { orders: number }[]): number[] {
  const top = Math.max(0, ...series.map((p) => p.orders));
  return series.map((p) => (top ? Math.round((p.orders / top) * 100) : 0));
}

export type NeedKey = 'check' | 'ship' | 'requests' | 'statement' | 'messages' | 'reviews';

export interface Need {
  key: NeedKey;
  count: number;
  href: string;
}

/** One row per open job, in the order a seller should do them; empty when all caught up. */
export function needsToday(facts: { toCheck?: number; toShip: number; requests: number; statementsDue: number; unread: number; toReview?: number }): Need[] {
  const rows: Need[] = [
    // Orders buyers placed on the deal's order page wait in the Inbox until the shop confirms them.
    { key: 'check', count: facts.toCheck ?? 0, href: '/inbox' },
    { key: 'ship', count: facts.toShip, href: '/creators/deals?tab=orders' },
    { key: 'requests', count: facts.requests, href: '/creators/applications' },
    { key: 'statement', count: facts.statementsDue, href: '/creators/money' },
    { key: 'messages', count: facts.unread, href: '/creators/inbox' },
    { key: 'reviews', count: facts.toReview ?? 0, href: '/creators/reviews' },
  ];
  return rows.filter((row) => row.count > 0);
}

/** "Good morning / afternoon / evening" by the hour in Dhaka. */
export function greetingKey(date: Date): 'sh.morning' | 'sh.afternoon' | 'sh.evening' {
  const hour = Number(new Intl.DateTimeFormat('en-GB', { hour: 'numeric', hourCycle: 'h23', timeZone: 'Asia/Dhaka' }).format(date));
  if (hour < 12) return 'sh.morning';
  if (hour < 17) return 'sh.afternoon';
  return 'sh.evening';
}
