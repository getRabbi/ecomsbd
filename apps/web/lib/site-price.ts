import { breakEven, choosable, type Plan } from './plans.ts';
import { payoutText, percentText } from './site-live.ts';
import type { Timeline } from './money-timeline.ts';
import type { SiteConfig, SiteOffer, SitePrices, SitePricing } from './site-config.ts';

/**
 * One source for every price on a public page (D1, D2).
 *
 * A page carries the prices its build read (`PriceFacts`) and, with them, the version that waits
 * for its day. `bookAt` says which numbers count at a moment: the live answer's when there is
 * one, else the build's, and in both the waiting version from its day on. So a visitor without
 * the API also reads the right fee after the change, and no two parts of a page can disagree:
 * nothing formats a price from anything else (`components/site/prices.tsx`).
 */

export type PriceLocale = 'en' | 'bn';

export interface PriceFacts {
  pricing: SitePricing | null;
  offers: SiteOffer[];
  /** The days of a payment, beside the prices: both come from the same answer. */
  timeline?: Timeline | null;
}

/** The prices that count at one moment. `null` prices: none is known, so none is shown. */
export interface PriceBook extends PriceFacts {
  /** Only while its day is still to come. */
  next: SitePricing['next'];
}

/** Which fee the waiting version changes: the page names only those. */
export function comingFees(now: SitePrices | null, next: SitePrices | null): { seller: boolean; payout: boolean } {
  if (!now || !next) return { seller: false, payout: false };
  const fees = (prices: SitePrices) => ['free', 'starter', 'pro'].map((code) => prices.plans.find((plan) => plan.code === code)?.seller_fee_bps ?? (code === 'free' ? prices.seller_fee_bps : null)).join();
  return { seller: fees(now) !== fees(next), payout: now.payout_fee_bps !== next.payout_fee_bps };
}

export function priceFacts(config: Pick<SiteConfig, 'pricing' | 'offers' | 'timeline'>): PriceFacts {
  return { pricing: config.pricing, offers: config.offers, timeline: config.timeline };
}

/** The fee of Free is the fee the page calls "the fee": taken from the plan, when there are plans. */
function oneFee<P extends SitePrices>(prices: P): P {
  const free = prices.plans.find((plan) => plan.code === 'free');
  return free ? { ...prices, seller_fee_bps: free.seller_fee_bps } : prices;
}

export function bookAt(facts: PriceFacts, now: number): PriceBook {
  const offers = facts.offers.filter((offer) => !(Date.parse(offer.ends_at) <= now));
  const { pricing, timeline = null } = facts;
  if (!pricing) return { pricing: null, offers, next: null, timeline };
  const { next, ...today } = pricing;
  if (next && Date.parse(next.effective_from) <= now) {
    const { effective_from: since, ...prices } = next;
    return { pricing: oneFee({ ...today, ...prices, since, next: null }), offers, next: null, timeline };
  }
  return { pricing: oneFee(pricing), offers, next, timeline };
}

/** The live answer when it has whole prices, else the build's. Never some of each. */
export function factsNow(build: PriceFacts, live: SiteConfig | null): PriceFacts {
  return live?.pricing ? { ...priceFacts(live), timeline: live.timeline ?? build.timeline } : { ...build, offers: live ? live.offers : build.offers };
}

export type PriceValues = Record<string, string>;

/** `{fee}`, `{creator}` and `{payout}` in a sentence, as the book says now. */
export function priceValues(prices: SitePrices, locale: PriceLocale): PriceValues {
  return {
    fee: percentText(prices.seller_fee_bps, locale),
    creator: percentText(prices.creator_fee_bps, locale),
  };
}

/**
 * One sentence with prices in it. `payout` is what it says instead while creators pay a fee when
 * they withdraw. Without a book the sentence stands only if it names no price.
 */
export function priceText(text: string, payout: string | undefined, prices: SitePrices | null, locale: PriceLocale, values: PriceValues = {}): string {
  const all = prices ? { ...priceValues(prices, locale), ...values } : values;
  return payoutText({ free: text, fee: payout ?? text, bps: prices?.payout_fee_bps ?? 0, locale, values: all });
}

/**
 * Where the slider of `/fees` ends (paisa a month): past the amount from which the dearest plan
 * is the cheapest, so every plan wins somewhere on it. Another price book moves it.
 */
export function sliderEnd(plans: Plan[]): number {
  const list = choosable(plans);
  const last = Math.max(0, ...list.slice(1).map((plan, i) => breakEven(list[i]!, plan) ?? 0));
  const step = 1_000_000;
  return Math.max(2 * step, Math.ceil((last * 1.4) / step) * step);
}
