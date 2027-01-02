/**
 * Q-10: a screen you come back to opens with what it showed last time.
 *
 * `useApi` starts empty on every visit, and the API is a long way from its readers, so
 * Home → Deals → Home meant waiting for Home all over again. The last answers of the
 * screens people go back and forth between are kept here; `useApi` draws one at once and
 * asks the API as always, so what is on screen is seconds old for a moment, never wrong
 * for long.
 *
 * What keeps that safe:
 * - this tab's memory only: nothing is written to the browser, a reload starts empty;
 * - one person in one shop: a sign-out, another account or a shop switch empties it;
 * - every write made here empties it (`lib/api.ts`), so nobody sees their own change undone;
 * - an answer asked for before any of those is not kept when it lands after it;
 * - only {@link SCREENS}: lists and figures. A form must never fill itself in from an old
 *   answer, so settings, profiles and single records are always fetched first.
 *
 * Until the first answer is here, a Home shows what the API itself kept of its last one
 * ({@link expectAnswers}); everything above holds for that too.
 *
 * Pure (no React, no config).
 */

/** Older than this is not shown again. */
export const KEEP_MS = 5 * 60_000;
export const MAX_KEPT = 80;

/** Lists, dashboards and counts; a path not listed here is fetched first, as before. */
const SCREENS: ReadonlySet<string> = new Set([
  // Network and Studio
  '/billing/entitlements',
  '/creators/explore',
  '/creators/inbox',
  '/creators/leaderboards',
  '/creators/price-range',
  '/creators/spotlight',
  '/discovery/creators/lookalike',
  '/discovery/creators/recommended',
  '/discovery/feed',
  '/discovery/seller/feed',
  '/early-access',
  '/hire/campaigns',
  '/hires',
  '/market/applications',
  '/market/attribution-claims',
  '/market/attributions',
  '/market/categories',
  '/market/contracts',
  '/market/creator/counts',
  '/market/disputes',
  '/market/earnings/summary',
  '/market/fee-invoices',
  '/market/invites',
  '/market/leaderboard',
  '/market/listings',
  '/market/money/summary',
  '/market/reviews',
  '/market/reviews/count',
  '/market/reviews/pending',
  '/market/sample-requests',
  '/market/saved',
  '/market/seller/analytics',
  '/market/seller/counts',
  '/market/seller-home',
  '/market/statements',
  '/market/threads',
  '/market/today',
  '/market/trust',
  '/network/access',
  '/network/brands',
  '/network/founding',
  '/network/profile-views',
  '/notifications',
  '/opportunities',
  '/public/site-config',
  '/shortlists',
  // Workstation
  '/analytics/home',
  '/analytics/insights/overview',
  '/analytics/insights/trend',
  '/analytics/profit',
  '/analytics/returns',
  '/analytics/rto/areas',
  '/analytics/rto/couriers',
  '/analytics/rto/patterns',
  '/analytics/rto/products',
  '/analytics/rto/summary',
  '/analytics/rto/trend',
  '/analytics/today',
  '/autopilot/today',
  '/campaigns',
  '/chat-orders',
  '/chat-orders/summary',
  '/customers/crm',
  '/expenses',
  '/forecasting/accuracy',
  '/forecasting/cash',
  '/forecasting/demand',
  '/money/aging',
  '/money/cashflow',
  '/money/couriers',
  '/money/receivables',
  '/money/summary',
  '/orders',
  '/payouts',
  '/procurement/payables',
  '/procurement/purchase-orders',
  '/procurement/stock',
  '/products/stock-summary',
  '/reconciliation/cases',
  '/reconciliation/items',
  '/reconciliation/summary',
]);

/** Whether a screen may open with this path's last answer. */
export function isScreen(path: string): boolean {
  return SCREENS.has(path.split('?', 1)[0] as string);
}

const kept = new Map<string, { data: unknown; at: number }>();
let owner: string | null = null;
let era = 0;

/** Taken when a request starts, given back with its answer. */
export function currentEra(): number {
  return era;
}

/** Keep an answer, unless something emptied the store since it was asked for. */
export function remember(question: string, data: unknown, askedIn: number): void {
  if (askedIn !== era) return;
  kept.delete(question); // to the end: the first key is always the oldest
  kept.set(question, { data, at: Date.now() });
  if (kept.size > MAX_KEPT) kept.delete(kept.keys().next().value as string);
}

/** The last answer to exactly this question, or null. */
export function recall<T>(question: string): T | null {
  const hit = kept.get(question);
  if (!hit) return null;
  if (Date.now() - hit.at > KEEP_MS) {
    kept.delete(question);
    return null;
  }
  return hit.data as T;
}

// The API keeps the last answers of both Homes for a short time (`POST /app/last`), for a visit
// that starts with this tab's memory empty. They come as one promise for all their questions.

/** Later than this the page is no longer opening, and the API's old answer helps nobody. */
export const COMING_MS = 30_000;
const coming = new Map<string, { answer: Promise<unknown>; at: number }>();

export function questionOf(path: string, query?: object): string {
  return `${path}|${JSON.stringify(query ?? {})}`;
}

/** `all` answers these questions as the API answered them last; a question it leaves out has none. */
export function expectAnswers(questions: readonly string[], all: Promise<Record<string, unknown>>): void {
  const at = Date.now();
  const safe = all.catch((): Record<string, unknown> => ({}));
  for (const question of questions) coming.set(question, { answer: safe.then((found) => found[question] ?? null), at });
}

/** What the API answered last, while this page opens; null: nothing was asked for. */
export function comingAnswer(question: string): Promise<unknown> | null {
  const hit = coming.get(question);
  return hit && Date.now() - hit.at <= COMING_MS ? hit.answer : null;
}

/** This question now fails (no access, gone): do not open with its old answer. */
export function forgetAnswer(question: string): void {
  kept.delete(question);
}

/** A write, a shop switch, a sign-out: start over. */
export function forgetAnswers(): void {
  era += 1;
  kept.clear();
  coming.clear();
}

/** The person signed in; anyone else (or nobody) starts empty. */
export function answersBelongTo(userId: string | null): void {
  if (userId !== owner) {
    owner = userId;
    forgetAnswers();
  }
}
