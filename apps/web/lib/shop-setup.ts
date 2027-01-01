/**
 * How ready the shop page is (seller final, D4 and D6). The API counts the points and knows
 * what is done (`app/market/seller_home.py`); here is where each step is done and the seven
 * lines the shop page shows them in.
 */
import { lineOf, type SetupLine } from './setup-line.ts';

export type ShopStepKey = 'logo' | 'phone' | 'page_or_website' | 'name' | 'category' | 'about' | 'cover' | 'blue_tick' | 'city';

export interface ShopStep {
  key: ShopStepKey;
  gain: number;
  done: boolean;
  /** The blue tick before the five things our team checks are there, or while they look. */
  locked: boolean;
  waiting: boolean;
}

export interface ShopSetup {
  score: number;
  steps: ShopStep[];
  status?: string;
  decided_at?: string | null;
  /** What our team asked to change. */
  reason?: string | null;
}

/** One line of the shop page: the logo, the name and the category are one. */
export type ShopPart = 'cover' | 'about' | 'who' | 'phone' | 'page' | 'city' | 'tick';

const PART: Record<ShopStepKey, ShopPart> = {
  cover: 'cover',
  about: 'about',
  logo: 'who',
  name: 'who',
  category: 'who',
  phone: 'phone',
  page_or_website: 'page',
  city: 'city',
  blue_tick: 'tick',
};
const PARTS: readonly ShopPart[] = ['who', 'phone', 'page', 'cover', 'about', 'city', 'tick'];

export const SHOP_PAGE = '/creators/shop-profile';
export const stepHref = (key: ShopStepKey): string => `${SHOP_PAGE}?edit=${PART[key]}`;

export const shopLine = (setup: ShopSetup): SetupLine<ShopStep> =>
  lineOf(setup.score, setup.steps.filter((step) => !step.done));

/** The next thing a shop can do itself; `null` when all is done or our team has the turn. */
export const nextStep = (setup: ShopSetup): ShopStep | null => shopLine(setup).main;

export const needsChange = (setup: ShopSetup): boolean => setup.status === 'DECLINED';

export const shopSetupPref = (tenantId: string): string => `ecomsbd.shopsetup.${tenantId}`;

export interface ShopRow {
  part: ShopPart;
  done: boolean;
  missing: ShopStepKey[];
  locked: boolean;
  waiting: boolean;
}

/** What is left first, then what is done. */
export function shopRows(setup: ShopSetup): ShopRow[] {
  const rows = PARTS.map((part) => {
    const steps = setup.steps.filter((step) => PART[step.key] === part);
    const missing = steps.filter((step) => !step.done);
    return {
      part,
      done: missing.length === 0,
      missing: missing.map((step) => step.key),
      locked: missing.some((step) => step.locked),
      waiting: missing.some((step) => step.waiting),
    };
  });
  return [...rows.filter((row) => !row.done), ...rows.filter((row) => row.done)];
}
