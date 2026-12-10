import type { Me, ShopSummary } from './me.ts';
import { workspaceKind, workspaceMode } from './me.ts';
import type { PlanCode, SiteFees } from './site-config.ts';

/**
 * WP-S5: Seller Home, the first screen of a NETWORK_SIMPLE shop. Pure
 * helpers, so the rules are tested without a browser.
 */

/** Seller features the site shows as early access (`POST /v1/early-access`). */
export const ACCESS_FEATURES = [
  'commission',
  'campaign',
  'direct',
  'swarm',
  'flat',
  'cpm',
  'cpc',
  'delivered',
  'views_youtube',
] as const;
export type AccessFeature = (typeof ACCESS_FEATURES)[number];

/** `?access=` from the site's "Request access" link; anything else is ignored. */
export function accessFeature(search: string): AccessFeature | null {
  const value = new URLSearchParams(search).get('access');
  return (ACCESS_FEATURES as readonly string[]).includes(value ?? '') ? (value as AccessFeature) : null;
}

export type StepKey = 'courier' | 'deal' | 'creator';
export type StepState = 'done' | 'todo' | 'early';

export interface SetupStep {
  key: StepKey;
  state: StepState;
  href: string;
}

export interface SetupFacts {
  couriers: number;
  /** Creator deals on for this shop (`market_available`). */
  market: boolean;
  listings: number;
  contracts: number;
  hires: number;
}

/**
 * Connect a courier, post the first deal, work with the first creator. While
 * the shop's creator deals are off, the last two are early access: the shop
 * asks, and nothing pretends the step can be done today.
 */
export function setupSteps(facts: SetupFacts): SetupStep[] {
  const marketState = (done: boolean): StepState => (!facts.market ? 'early' : done ? 'done' : 'todo');
  return [
    { key: 'courier', state: facts.couriers > 0 ? 'done' : 'todo', href: '/couriers' },
    { key: 'deal', state: marketState(facts.listings > 0), href: '/creators/deals' },
    { key: 'creator', state: marketState(facts.contracts + facts.hires > 0), href: '/creators' },
  ];
}

export interface CreatorResults {
  creators: number;
  payablePaisa: number;
  paidPaisa: number;
  hires: number;
}

type StatementTotals = Partial<Record<string, { count: number; amount_paisa: number }>>;

/** What creators have done for the shop: who works with it, what it owes and has paid. */
export function creatorResults(
  statements: StatementTotals | undefined,
  contracts: { status: string; counterpart: { handle?: string | null; name?: string } }[],
  hires: number,
): CreatorResults {
  const amount = (...states: string[]) => states.reduce((sum, state) => sum + (statements?.[state]?.amount_paisa ?? 0), 0);
  const working = new Set(
    contracts
      .filter((contract) => contract.status !== 'ENDED')
      .map((contract) => contract.counterpart.handle ?? contract.counterpart.name ?? ''),
  );
  working.delete('');
  return {
    creators: working.size,
    payablePaisa: amount('OPEN', 'OVERDUE', 'DISPUTED'),
    paidPaisa: amount('PAID_MARKED', 'SETTLED'),
    hires,
  };
}

export function hasResults(results: CreatorResults): boolean {
  return results.creators + results.hires > 0 || results.payablePaisa + results.paidPaisa > 0;
}

/**
 * The plan upsell on Seller Home: only while plans are being sold, only on
 * Free, only when Starter's deal fee is actually lower, and never while a
 * launch offer sets one fee for everyone. The numbers are the API's own.
 */
export function dealFeeSaving(
  fees: SiteFees | null | undefined,
  plan: string | null | undefined,
  plansOnSale: boolean,
): { fromBps: number; toBps: number } | null {
  if (!fees || !plansOnSale || fees.market_promo) return null;
  if ((plan ?? '').toLowerCase() !== ('free' satisfies PlanCode)) return null;
  const fromBps = fees.market_seller_bps.free;
  const toBps = fees.market_seller_bps.starter;
  return toBps < fromBps ? { fromBps, toBps } : null;
}

/**
 * Whether the header shows Network | Business: a shop in NETWORK_SIMPLE, a
 * shop whose creator deals are on, or a seller who came from the public site
 * and has switched Business on. A shop with none of these (every shop from
 * before the site) sees no change.
 */
export function showModeSwitch(me: Me | null, shop: ShopSummary | undefined): boolean {
  if (!me || !shop || workspaceKind(shop) !== 'SELLER') return false;
  return workspaceMode(shop) === 'NETWORK_SIMPLE' || me.market_available === true || me.signup_intent === 'SELLER';
}
