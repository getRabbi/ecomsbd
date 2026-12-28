/**
 * Listings (LISTINGS_PROMPT.md, L1–L12): the "Post a listing" wizard, the
 * seller's listing page and the creator's deal page. Pure helpers and the
 * strings (EN + BN) only: the screens live in `components/listings/`.
 *
 * Every number a screen shows is either real (from the API) or an estimate
 * that says so (L12).
 */

import { buyerDiscountPaisa, estimateCommission } from './commission.ts';
import { toBnDigits } from './digits.ts';
import type { ListingView, Terms } from './market';
import { noticeDay } from './market-deals.ts';
import { writeHundredths } from './numbers.ts';

// ----------------------------------------------------------------- types ---

export type Goal = 'sell' | 'content';
export type Basis = 'PERCENT' | 'FIXED';
export type JoinMode = 'OPEN' | 'APPROVAL';
export type Destination = 'FORM' | 'MESSENGER' | 'WHATSAPP' | 'WEBSITE';
export type Platform = 'FACEBOOK' | 'INSTAGRAM' | 'TIKTOK' | 'YOUTUBE' | 'WHATSAPP';

export const PLATFORMS: Platform[] = ['FACEBOOK', 'TIKTOK', 'YOUTUBE', 'INSTAGRAM', 'WHATSAPP'];
export const DESTINATIONS: Destination[] = ['FORM', 'MESSENGER', 'WHATSAPP', 'WEBSITE'];
export const STEP_COUNT = 7;

export interface Brief {
  points: string[];
  do: string | null;
  dont: string | null;
  hashtags: string[];
}

export interface Requirements {
  niches?: string[];
  platforms?: Platform[];
  min_followers?: number;
  min_level?: number;
}

/** "From this many delivered in a month, this rate." */
export interface TierDraft {
  after: number;
  pct: number;
}

/** The wizard's whole state; autosaved (L-2) except the photo files. */
export interface ListingDraft {
  v: 1;
  step: number;
  goal: Goal;
  productMode: 'pick' | 'new';
  productId: string | null;
  productName: string;
  productPricePaisa: number;
  newName: string;
  newPrice: string;
  newCategory: string;
  newDescEn: string;
  newDescBn: string;
  newStock: boolean;
  basis: Basis;
  ratePct: number;
  fixedTaka: number;
  discountPct: number;
  samples: boolean;
  bonusTaka: number;
  capTaka: number;
  tierAfter: number;
  tierPct: number;
  /** The steps after the first one (QA-03: a deal may have several). */
  moreTiers: TierDraft[];
  join: JoinMode;
  niches: string[];
  platforms: Platform[];
  minFollowers: number;
  minLevel: number;
  maxCreators: number | null;
  endsAt: string;
  destination: Destination;
  destinationUrl: string;
  points: [string, string, string];
  doText: string;
  dontText: string;
  hashtags: string;
  /** Set once the server made the listing (retries resume from there). */
  listingId: string | null;
  /**
   * QA-03: the saved listing's own terms. The wizard shows some of them; the
   * rest (window, hold, scope, dates, eligibility) go back exactly as they came.
   */
  baseTerms: Terms | null;
  /** The draft as the saved listing gave it: only what differs from it is an edit. */
  origin: DraftFields | null;
}

export type DraftFields = Omit<ListingDraft, 'origin' | 'step'>;

export function emptyDraft(): ListingDraft {
  return {
    v: 1,
    step: 1,
    goal: 'sell',
    productMode: 'pick',
    productId: null,
    productName: '',
    productPricePaisa: 0,
    newName: '',
    newPrice: '',
    newCategory: '',
    newDescEn: '',
    newDescBn: '',
    newStock: false,
    basis: 'PERCENT',
    ratePct: 10,
    fixedTaka: 100,
    discountPct: 0,
    samples: false,
    bonusTaka: 0,
    capTaka: 0,
    tierAfter: 0,
    tierPct: 0,
    moreTiers: [],
    join: 'OPEN',
    niches: [],
    platforms: [],
    minFollowers: 0,
    minLevel: 1,
    maxCreators: null,
    endsAt: '',
    destination: 'FORM',
    destinationUrl: '',
    points: ['', '', ''],
    doText: '',
    dontText: '',
    hashtags: '',
    listingId: null,
    baseTerms: null,
    origin: null,
  };
}

/** A stored draft, or null when it is missing or from another shape. */
export function readDraft(raw: string | null): ListingDraft | null {
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as Partial<ListingDraft>;
    if (!parsed || parsed.v !== 1) return null;
    const base = emptyDraft();
    const merged = { ...base, ...parsed } as ListingDraft;
    merged.step = clampInt(merged.step, 1, STEP_COUNT);
    if (!Array.isArray(merged.points) || merged.points.length !== 3) merged.points = base.points;
    if (!Array.isArray(merged.moreTiers)) merged.moreTiers = base.moreTiers;
    return merged;
  } catch {
    return null;
  }
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/**
 * The edit screen's draft: the saved listing, with the edits this device kept on
 * top (QA-03). The listing may have changed since, on the phone or by a colleague,
 * so a kept draft gives only what the seller changed in it; the rest is the
 * listing's as it is now.
 */
export function resumeEdit(raw: string | null, listing: ListingView & Record<string, unknown>): ListingDraft {
  const now = draftFromListing(listing);
  const kept = readDraft(raw);
  if (!kept || !raw || kept.listingId !== listing.id) return now;
  // Only what was really stored: a draft from before a field existed says nothing about it.
  const stored = JSON.parse(raw) as Partial<ListingDraft>;
  const from: Partial<ListingDraft> = kept.origin ?? now;
  const edits = Object.fromEntries(
    Object.keys(stored)
      .filter((key) => !['v', 'step', 'origin', 'baseTerms', 'listingId', 'productId', 'productName', 'productPricePaisa'].includes(key))
      .filter((key) => !same(kept[key as keyof ListingDraft], from[key as keyof ListingDraft]))
      .map((key) => [key, kept[key as keyof ListingDraft]]),
  );
  return { ...now, ...edits, step: kept.step };
}

export function draftKey(tenantId: string | null | undefined, listingId?: string | null): string {
  return `ecomsbd.listing-draft.${tenantId ?? 'none'}.${listingId ?? 'new'}`;
}

// ------------------------------------------------------------------ money ---

export function clampInt(value: unknown, min: number, max: number): number {
  const n = Math.round(Number(value));
  if (!Number.isFinite(n)) return min;
  return Math.min(max, Math.max(min, n));
}

/** `"2,450"`, `"২৪৫০"` or `"2450.50"` → paisa; 0 when unreadable. */
export function takaToPaisa(text: string): number {
  const digits = String(text ?? '')
    .replace(/[০-৯]/g, (d) => String('০১২৩৪৫৬৭৮৯'.indexOf(d)))
    .replace(/[,\s৳]/g, '');
  const n = Number(digits);
  return Number.isFinite(n) && n > 0 ? Math.round(n * 100) : 0;
}

/** A percent of the draft in basis points: 12.5 is 1250, never 13% (QA-03). */
export function pctToBps(pct: number, minPct: number, maxPct: number): number {
  return clampInt(Number(pct) * 100, minPct * 100, maxPct * 100);
}

/** 12.5 → "12.5", 12.34 → "12.34", 10 → "10". */
export function pctText(pct: number): string {
  return writeHundredths(Math.round(pct * 100));
}

/** The price a buyer pays with a creator's code. */
export function buyerPricePaisa(pricePaisa: number, discountPct: number): number {
  return pricePaisa - buyerDiscountPaisa(pricePaisa, pctToBps(discountPct, 0, 30));
}

/**
 * What a creator earns per delivered order (an estimate: the real figure uses
 * the delivered order's own price). Percent of the discounted price, or fixed;
 * a cap lowers it.
 */
export function earnPerOrderPaisa(d: Pick<ListingDraft, 'basis' | 'ratePct' | 'fixedTaka' | 'discountPct' | 'capTaka'>, pricePaisa: number): number {
  return estimateCommission(
    {
      basis: d.basis,
      rate_bps: pctToBps(d.ratePct, 0, 100),
      fixed_paisa_per_unit: Math.round(d.fixedTaka * 100),
      customer_discount_bps: pctToBps(d.discountPct, 0, 30),
      cap_paisa_per_order: d.capTaka > 0 ? Math.round(d.capTaka * 100) : null,
    },
    pricePaisa,
  ).commissionPaisa;
}

export interface ListingPreview {
  kind: 'Creator' | 'Buyer' | 'Website' | 'MESSENGER' | 'WHATSAPP';
  /** `null`: there is no page of ours or theirs to open, only the sentence. */
  href: string | null;
}

/**
 * QA-08: the pages a live listing really has, each by its own name. The creator's page (terms
 * and earnings), then where buyers order: our order form, the shop's own page, or a chat.
 * `view=preview` makes the order form send nothing; `preview` is a test shop's one-hour key.
 */
export function listingPreviews(
  listing: { slug: string; destination: string; destination_url?: string | null; preview?: string | null },
  origin: string,
  locale: string,
): ListingPreview[] {
  const root = locale === 'bn' ? `${origin}/bn` : origin;
  const key = listing.preview ? `preview=${encodeURIComponent(listing.preview)}` : '';
  const page = (path: string, ...query: string[]) => {
    const asked = query.filter(Boolean).join('&');
    return `${root}/${path}/${listing.slug}${asked ? `?${asked}` : ''}`;
  };
  const creator: ListingPreview = { kind: 'Creator', href: page('deals', key) };
  switch (listing.destination) {
    case 'FORM':
      return [creator, { kind: 'Buyer', href: page('o', 'view=preview', key) }];
    case 'WEBSITE':
      return listing.destination_url?.startsWith('https://') ? [creator, { kind: 'Website', href: listing.destination_url }] : [creator];
    case 'MESSENGER':
    case 'WHATSAPP':
      return [creator, { kind: listing.destination, href: null }];
    default:
      return [creator];
  }
}

/** What one delivered order pays, from saved terms (deal cards, the creator page). */
export function earnFromTerms(terms: Terms | null | undefined, pricePaisa: number): number {
  return terms ? estimateCommission(terms, pricePaisa).commissionPaisa : 0;
}

/** The example on "Your cost, clearly": 20 delivered a month (labelled as an example). */
export const EXAMPLE_MONTHLY_SALES = 20;

// -------------------------------------------------------- draft → payloads ---

/** The draft's higher rates in order; a row left empty is no step. */
function tiersOf(d: ListingDraft): TierDraft[] {
  return [{ after: d.tierAfter, pct: d.tierPct }, ...d.moreTiers].filter((tier) => tier.after > 0 || tier.pct > 0);
}

/** Every step needs both numbers, and pays more, later, than the one before it. */
function tiersOk(d: ListingDraft): boolean {
  let before: TierDraft = { after: 0, pct: d.ratePct };
  return tiersOf(d).every((tier) => {
    const fine = tier.after > before.after && tier.pct > before.pct;
    before = tier;
    return fine;
  });
}

/**
 * The terms to send. A new listing sends what the wizard shows. Over saved terms
 * (QA-03) only an edited field is written; everything else, shown here or not,
 * goes back exactly as it came.
 */
export function termsPayload(d: ListingDraft): Record<string, unknown> {
  const percent = d.basis === 'PERCENT';
  const rate = percent ? pctToBps(d.ratePct, 1, 100) : null;
  const fixed = percent ? null : Math.round(Math.max(0, d.fixedTaka) * 100);
  const bonus = d.bonusTaka > 0 ? Math.round(d.bonusTaka * 100) : 0;
  const cap = d.capTaka > 0 ? Math.round(d.capTaka * 100) : null;
  const tiers =
    percent && tiersOk(d)
      ? tiersOf(d).map((tier) => ({ min_delivered_in_month: clampInt(tier.after, 1, 100_000), rate_bps: pctToBps(tier.pct, 1, 100) }))
      : [];
  const discount = pctToBps(d.discountPct, 0, 30);
  if (!d.baseTerms) {
    return {
      basis: d.basis,
      customer_discount_bps: discount,
      samples_allowed: d.samples,
      ...(percent ? { rate_bps: rate } : { fixed_paisa_per_unit: fixed }),
      ...(bonus ? { new_customer_bonus_paisa: bonus } : {}),
      ...(cap ? { cap_paisa_per_order: cap } : {}),
      ...(tiers.length ? { tiers } : {}),
    };
  }
  const edited = (...keys: (keyof DraftFields)[]) => keys.some((key) => !d.origin || !same(d[key], d.origin[key]));
  return {
    ...d.baseTerms,
    ...(edited('basis', 'ratePct', 'fixedTaka') ? { basis: d.basis, rate_bps: rate, fixed_paisa_per_unit: fixed } : {}),
    ...(edited('discountPct') ? { customer_discount_bps: discount } : {}),
    ...(edited('samples') ? { samples_allowed: d.samples } : {}),
    ...(edited('bonusTaka') ? { new_customer_bonus_paisa: bonus } : {}),
    ...(edited('capTaka') ? { cap_paisa_per_order: cap } : {}),
    ...(edited('basis', 'tierAfter', 'tierPct', 'moreTiers') ? { tiers } : {}),
  };
}

/** Whether saving would write new terms; the same contract is never sent again. */
export function termsChanged(d: ListingDraft): boolean {
  return !d.baseTerms || !same(termsPayload(d), d.baseTerms);
}

/** What the wizard shows of saved terms (a listing's, or the shop's deal defaults). */
export function termsFields(
  terms: Terms,
): Pick<ListingDraft, 'basis' | 'ratePct' | 'fixedTaka' | 'discountPct' | 'samples' | 'bonusTaka' | 'capTaka' | 'tierAfter' | 'tierPct' | 'moreTiers'> {
  const d = emptyDraft();
  const tiers = (Array.isArray(terms.tiers) ? (terms.tiers as { min_delivered_in_month: number; rate_bps: number }[]) : []).map(
    (tier) => ({ after: tier.min_delivered_in_month, pct: tier.rate_bps / 100 }),
  );
  return {
    basis: terms.basis === 'FIXED' ? 'FIXED' : 'PERCENT',
    ratePct: terms.rate_bps ? Number(terms.rate_bps) / 100 : d.ratePct,
    fixedTaka: terms.fixed_paisa_per_unit ? Number(terms.fixed_paisa_per_unit) / 100 : d.fixedTaka,
    discountPct: Number(terms.customer_discount_bps ?? 0) / 100,
    samples: Boolean(terms.samples_allowed),
    bonusTaka: Number(terms.new_customer_bonus_paisa ?? 0) / 100,
    capTaka: terms.cap_paisa_per_order ? Number(terms.cap_paisa_per_order) / 100 : 0,
    tierAfter: tiers[0]?.after ?? 0,
    tierPct: tiers[0]?.pct ?? 0,
    moreTiers: tiers.slice(1),
  };
}

export function requirementsPayload(d: DraftFields): Requirements {
  const rule: Requirements = {
    niches: [...d.niches],
    platforms: [...d.platforms],
    min_followers: Math.max(0, Math.round(d.minFollowers)),
  };
  if (d.minLevel > 1) rule.min_level = clampInt(d.minLevel, 1, 4);
  return rule;
}

export function briefPayload(d: DraftFields): Brief | null {
  const points = d.points.map((p) => p.trim()).filter(Boolean);
  const hashtags = d.hashtags
    .split(/[\s,]+/)
    .map((tag) => tag.replace(/^#+/, '').trim())
    .filter(Boolean)
    .map((tag) => `#${tag}`);
  if (!points.length && !d.doText.trim() && !d.dontText.trim() && !hashtags.length) return null;
  return { points, do: d.doText.trim() || null, dont: d.dontText.trim() || null, hashtags };
}

/** PATCH body for everything after the product; for a saved listing only what was edited (QA-03). */
export function listingPatch(d: ListingDraft): Record<string, unknown> {
  const all = fullPatch(d);
  if (!d.origin) return all;
  const was = fullPatch(d.origin);
  return Object.fromEntries(Object.entries(all).filter(([key, value]) => !same(value, was[key])));
}

function fullPatch(d: DraftFields): Record<string, unknown> {
  return {
    deal_mode: d.join,
    auto_approve: requirementsPayload(d),
    max_creators: d.maxCreators && d.maxCreators > 0 ? d.maxCreators : null,
    ends_at: d.endsAt ? new Date(`${d.endsAt}T23:59:00+06:00`).toISOString() : null,
    destination: d.destination,
    destination_url: d.destination === 'WEBSITE' ? d.destinationUrl.trim() : null,
    brief: briefPayload(d),
  };
}

export function httpsUrlOk(url: string): boolean {
  return /^https:\/\/[a-z0-9.-]+\.[a-z]{2,}(?::\d{2,5})?(?:[/?#]\S*)?$/i.test(url.trim());
}

export interface DraftProblem {
  step: number;
  key: ListingsKey;
}

/** What is wrong on one step, or null when it is complete (QA-07). */
export function stepProblem(d: ListingDraft, step: number): DraftProblem | null {
  const at = (key: ListingsKey): DraftProblem => ({ step, key });
  if (step === 1) return d.goal !== 'sell' ? at('ls.err.goal') : null;
  if (step === 2) {
    if (d.productMode === 'new' && !d.listingId) {
      if (d.newName.trim().length < 3) return at('ls.err.name');
      if (takaToPaisa(d.newPrice) <= 0) return at('ls.err.price');
      return d.newCategory ? null : at('ls.err.category');
    }
    if (!d.productId && !d.listingId) return at('ls.err.product');
    return d.productPricePaisa > 0 ? null : at('ls.err.noPrice');
  }
  if (step === 3) {
    if (d.basis === 'FIXED') return d.fixedTaka < 30 ? at('ls.err.fixed') : null;
    if (d.ratePct < 5 || d.ratePct > 50) return at('ls.err.rate');
    return tiersOk(d) ? null : at('ls.err.tiers');
  }
  if (step === 5) return d.destination === 'WEBSITE' && !httpsUrlOk(d.destinationUrl) ? at('ls.err.url') : null;
  return null;
}

/**
 * The first gap up to `last`, or null when those steps are complete. The wizard
 * sends the seller back to it, from Next, from the step list and from Publish.
 */
export function firstProblem(d: ListingDraft, last: number = STEP_COUNT): DraftProblem | null {
  for (let step = 1; step <= last; step += 1) {
    const found = stepProblem(d, step);
    if (found) return found;
  }
  return null;
}

/** A saved listing back into a draft (the edit screen, L11). */
export function draftFromListing(listing: ListingView & Record<string, unknown>): ListingDraft {
  const { step: _step, origin: _origin, ...empty } = emptyDraft();
  const rule = (listing.auto_approve ?? {}) as Requirements;
  const brief = (listing.brief ?? null) as Brief | null;
  const fields: DraftFields = {
    ...empty,
    productMode: 'pick',
    productId: listing.product_id,
    productName: listing.title_en,
    productPricePaisa: listing.display_price_paisa,
    ...(listing.terms ? termsFields(listing.terms) : {}),
    join: listing.deal_mode === 'APPROVAL' ? 'APPROVAL' : 'OPEN',
    niches: rule.niches ?? [],
    platforms: rule.platforms ?? [],
    minFollowers: rule.min_followers ?? 0,
    minLevel: rule.min_level ?? 1,
    maxCreators: (listing.max_creators as number | null) ?? null,
    endsAt: typeof listing.ends_at === 'string' ? dhakaDate(listing.ends_at) : '',
    destination: (listing.destination as Destination) ?? 'FORM',
    destinationUrl: (listing.destination_url as string | null) ?? '',
    points: [brief?.points[0] ?? '', brief?.points[1] ?? '', brief?.points[2] ?? ''],
    doText: brief?.do ?? '',
    dontText: brief?.dont ?? '',
    hashtags: (brief?.hashtags ?? []).join(' '),
    listingId: listing.id,
    baseTerms: listing.terms ?? null,
  };
  return { ...fields, step: 3, origin: fields };
}

/** The calendar day in Bangladesh, as a date input writes it. */
function dhakaDate(iso: string): string {
  return new Date(iso).toLocaleDateString('en-CA', { timeZone: 'Asia/Dhaka' });
}

/**
 * The saved terms this wizard has no field for, when they are not the usual ones.
 * They go back unchanged, and the seller is told so (QA-03).
 */
export function keptParts(terms: Terms | null): (TermsPart | 'dates')[] {
  if (!terms) return [];
  const who = (terms.eligibility ?? {}) as { min_level?: number; districts?: string[] | null };
  const kept: (TermsPart | 'dates' | false)[] = [
    terms.scope === 'WHOLE_ORDER' && 'scope',
    Number(terms.attribution_window_days ?? 7) !== 7 && 'window',
    terms.hold_days_override != null && 'hold',
    Boolean(terms.valid_from || terms.valid_until) && 'dates',
    Number(who.min_level ?? 1) > 1 && 'level',
    Boolean(who.districts?.length) && 'districts',
  ];
  return kept.filter((part): part is TermsPart | 'dates' => part !== false);
}

// ------------------------------------------- what a terms edit does (QA-04) ---

/** The parts of a deal that `backend/app/market/terms.py::assess` can name. */
export type TermsPart = 'commission' | 'tiers' | 'cap' | 'bonus' | 'window' | 'hold' | 'scope' | 'level' | 'districts';

/** `POST /market/listings/{id}/terms/preview`: the rule that saving applies. */
export interface TermsEffect {
  change: 'NEW' | 'IMPROVEMENT' | 'REDUCTION' | 'NEUTRAL';
  worse: TermsPart[];
  better: TermsPart[];
  same: boolean;
  notice_days: number;
  /** When the last waiting creator gets the new terms; null when nobody waits. */
  effective_at: string | null;
  creators_now: number;
  creators_waiting: number;
  creators_private: number;
  problems?: string[];
}

/** What the seller reads before saving, one sentence each. */
export function effectLines(
  effect: TermsEffect,
  locale: 'en' | 'bn',
  t: (key: ListingsKey, values?: Record<string, string | number>) => string,
): string[] {
  const num = (n: number) => (locale === 'bn' ? toBnDigits(String(n)) : String(n));
  const parts = (list: TermsPart[]) => list.map((part) => t(`ls.part.${part}`)).join(', ');
  const lines: string[] = [];
  if (effect.same) lines.push(t('ls.effect.same'));
  else if (effect.change === 'REDUCTION') {
    lines.push(t('ls.effect.lower', { what: parts(effect.worse) }));
    if (effect.better.length) lines.push(t('ls.effect.alsoBetter', { what: parts(effect.better) }));
    if (effect.creators_waiting && effect.effective_at) {
      lines.push(
        t('ls.effect.wait', {
          n: num(effect.creators_waiting),
          days: num(effect.notice_days),
          date: noticeDay(effect.effective_at, locale),
        }),
      );
    }
    if (effect.creators_now) lines.push(t('ls.effect.now', { n: num(effect.creators_now) }));
  } else {
    lines.push(effect.change === 'IMPROVEMENT' ? t('ls.effect.better', { what: parts(effect.better) }) : t('ls.effect.neutral'));
    if (effect.creators_now) lines.push(t('ls.effect.now', { n: num(effect.creators_now) }));
  }
  if (!effect.same && effect.creators_now + effect.creators_waiting === 0) lines.push(t('ls.effect.nobody'));
  if (!effect.same && effect.creators_private) lines.push(t('ls.effect.private', { n: num(effect.creators_private) }));
  return lines;
}

/**
 * L11: whether an edit raises or lowers one order's earning. What reaches
 * creators, and when, is the server's answer (`TermsEffect`): a bonus, a window
 * or a step can get worse while this number stays the same.
 */
export function editEffect(before: number, after: number): 'better' | 'lower' | 'same' {
  if (after > before) return 'better';
  if (after < before) return 'lower';
  return 'same';
}

// ------------------------------------------------------- seller page bits ---

/** The 4-hour window with the most orders (Dhaka hours), or null below 5 orders. */
export function bestWindow(hours: number[], counted: number): { from: number; to: number } | null {
  if (counted < 5 || hours.length !== 24) return null;
  let best = -1;
  let from = 0;
  for (let start = 0; start < 24; start += 1) {
    let sum = 0;
    for (let k = 0; k < 4; k += 1) sum += hours[(start + k) % 24] ?? 0;
    if (sum > best) {
      best = sum;
      from = start;
    }
  }
  return best > 0 ? { from, to: (from + 4) % 24 } : null;
}

export function hourLabel(hour: number, locale: 'en' | 'bn'): string {
  const h = ((hour % 24) + 24) % 24;
  const twelve = h % 12 === 0 ? 12 : h % 12;
  const text = `${twelve} ${h < 12 ? 'am' : 'pm'}`;
  return locale === 'bn' ? toBnDigits(text.replace('am', 'এএম').replace('pm', 'পিএম')) : text;
}

/** Clicks that became orders, as a percent with one decimal; null without clicks. */
export function conversion(orders: number, clicks: number): string | null {
  if (!clicks) return null;
  return `${(Math.round((orders / clicks) * 1000) / 10).toFixed(1)}%`;
}

export { toBnDigits };

export function followersLabel(n: number): string {
  if (n >= 1_000_000) return `${Math.round(n / 100_000) / 10}M`;
  if (n >= 1000) return `${Math.round(n / 100) / 10}K`;
  return String(n);
}

// ------------------------------------------------- creator side (L9, L10) ---

export interface DealFilters {
  niche: string;
  minEarnPaisa: number;
  discountOnly: boolean;
  /** Q-1 L10: only shops whose first deal went live in the last NEW_SHOP_DAYS days. */
  newShopsOnly: boolean;
}

export const NO_DEAL_FILTERS: DealFilters = { niche: '', minEarnPaisa: 0, discountOnly: false, newShopsOnly: false };
export const NEW_SHOP_DAYS = 30;
export const EARN_STEPS = [0, 10_000, 20_000, 50_000];

interface FeedDeal {
  category: string;
  display_price_paisa: number;
  commission?: Terms | null;
  per_delivered_paisa: number;
  /** Q-1 (a72001): when the shop first published any deal. */
  shop_first_published_at?: string | null;
}

/** L10 "New shops": the shop's first deal went live within NEW_SHOP_DAYS of `now`. */
export function isNewShop(item: Pick<FeedDeal, 'shop_first_published_at'>, now: number = Date.now()): boolean {
  const first = item.shop_first_published_at ? Date.parse(item.shop_first_published_at) : Number.NaN;
  return Number.isFinite(first) && now - first <= NEW_SHOP_DAYS * 86_400_000;
}

/** "You earn ~৳X" on a card: from the terms when the feed has them. */
export function cardEarnPaisa(item: FeedDeal): number {
  return item.commission && item.commission.basis ? earnFromTerms(item.commission, item.display_price_paisa) : item.per_delivered_paisa;
}

export function cardDiscountPct(item: FeedDeal): number {
  return Number(item.commission?.customer_discount_bps ?? 0) / 100;
}

/** L10 filters over the deals the feed has loaded. */
export function filterDeals<T extends FeedDeal>(items: T[], f: DealFilters, now: number = Date.now()): T[] {
  return items.filter(
    (item) =>
      (!f.niche || item.category === f.niche) &&
      cardEarnPaisa(item) >= f.minEarnPaisa &&
      (!f.discountOnly || cardDiscountPct(item) > 0) &&
      (!f.newShopsOnly || isNewShop(item, now)),
  );
}

// ---------------------------------------------------------------- strings ---

export const listingsEn = {
  'ls.title': 'Post a listing',
  'ls.editTitle': 'Edit listing',
  'ls.saved': 'Draft saved',
  'ls.savedLocal': 'Draft saved on this device',
  'ls.saveExit': 'Save and exit',
  'ls.next': 'Next',
  'ls.back': 'Back',
  'ls.publish': 'Publish listing',
  'ls.saveDraft': 'Save draft',
  'ls.saveChanges': 'Save changes',
  'ls.edit': 'Edit',
  'ls.step1': 'What you need',
  'ls.step2': 'Product',
  'ls.step3': 'Commission',
  'ls.step4': 'Creators',
  'ls.step5': 'Where buyers order',
  'ls.step6': 'Brief',
  'ls.step7': 'Check and publish',
  'ls.s1.title': 'What do you need from creators?',
  'ls.s1.sub': 'You can post more listings later. Pick one to start.',
  'ls.s1.sell': 'Sell my product through creators',
  'ls.s1.sellBody': 'Creators share your product with their own link and code. You pay a commission only when an order is delivered.',
  'ls.s1.content': 'Get content made',
  'ls.s1.contentBody': 'Pay a fixed price for a video, Reels or a live session, or post a brief and compare bids.',
  'ls.live': 'Live',
  'ls.early': 'Early access',
  'ls.s1.contentOpen': 'Paid content is open for your shop.',
  'ls.s1.contentGo': 'Write a content brief',
  'ls.s2.title': 'Which product?',
  'ls.s2.sub': 'No Workstation needed. A product you add here is saved to your shop.',
  'ls.s2.pick': 'Pick a product',
  'ls.s2.new': 'Add a new product',
  'ls.s2.search': 'Search your products',
  'ls.s2.none': 'No products yet. Add a new one here.',
  'ls.s2.name': 'Product name',
  'ls.s2.price': 'Price (৳)',
  'ls.s2.category': 'Category',
  'ls.s2.photos': 'Photos (up to 6)',
  'ls.s2.addPhoto': '+ Add photo',
  'ls.s2.photoNote': 'Photos are not kept in the saved draft; add them again if you come back later.',
  'ls.s2.descEn': 'Short description (English)',
  'ls.s2.descBn': 'Short description (বাংলা)',
  'ls.s2.stock': 'Track stock for this product',
  'ls.s2.stockHint': 'Off: the Workstation shows the product without counting stock. You can turn it on later.',
  'ls.s3.title': 'What do creators earn?',
  'ls.s3.sub': 'You pay only for delivered orders. Returns never cost you a commission.',
  'ls.s3.pct': 'Percent of the sale',
  'ls.s3.fixed': 'Fixed taka per order',
  'ls.s3.rate': 'Commission',
  'ls.s3.taka': 'Taka per delivered order',
  'ls.s3.discount': "Buyer discount with a creator's code",
  'ls.s3.discountHint': 'A discount gives buyers a reason to use the code.',
  'ls.s3.samples': 'Free samples for approved creators',
  'ls.s3.samplesBody': 'Creators who hold the product make better videos. Samples go out as a normal order.',
  'ls.s3.more': 'More options: bonus for a new customer, higher rate after many sales, cap per order',
  'ls.s3.moreBody': 'Set them now or later. Creators see every change before it applies to them.',
  'ls.s3.bonus': 'Bonus for a new customer (৳)',
  'ls.s3.tierAfter': 'Higher rate after this many delivered in a month',
  'ls.s3.tierPct': 'Higher rate (%)',
  'ls.s3.cap': 'Cap per order (৳, 0 = none)',
  'ls.s3.nextTier': 'Then, after this many delivered in a month',
  'ls.s3.kept': 'Kept as they are, because they are not edited here: {what}.',
  'ls.effect.checking': 'Checking what this changes for creators on the deal…',
  'ls.effect.failed': 'We could not check what this changes for creators. You can still save: a better deal applies at once, and a lower one gives them the notice first.',
  'ls.effect.same': 'The deal terms are the same as now. Saving does not change them for anyone.',
  'ls.effect.neutral': 'This does not change what creators earn.',
  'ls.effect.better': 'This is better for creators: {what}.',
  'ls.effect.lower': 'This is worse for creators: {what}.',
  'ls.effect.alsoBetter': 'It is also better in one way, but the whole change counts as worse: {what}.',
  'ls.effect.wait': 'Creators on the old terms: {n}. We tell them now, with {days} days of notice. The new terms apply to them from {date}, or as soon as they accept.',
  'ls.effect.now': 'It applies at once to the creators on this deal: {n}.',
  'ls.effect.nobody': 'No creator on this deal is on these terms. Creators who join from now on get the new ones.',
  'ls.effect.private': 'Creators with their own agreed terms, which stay as they are: {n}.',
  'ls.effect.bounds': 'These terms are outside the marketplace limits, so they cannot be saved. Check the commission, the fixed amount, the cap and the steps.',
  'ls.part.commission': 'what one order pays',
  'ls.part.tiers': 'the higher rate after many sales',
  'ls.part.cap': 'the cap per order',
  'ls.part.bonus': 'the bonus for a new customer',
  'ls.part.window': 'how many days a click counts',
  'ls.part.hold': 'how long the money waits',
  'ls.part.scope': 'which products in the order count',
  'ls.part.level': 'the creator level needed',
  'ls.part.districts': 'the districts that count',
  'ls.part.dates': 'the dates the deal is valid',
  'ls.s4.title': 'Which creators?',
  'ls.s4.sub': 'Only verified creators can join any listing.',
  'ls.s4.open': 'Anyone who matches, instantly',
  'ls.s4.openBody': 'More creators start sooner. You can pause anyone later.',
  'ls.s4.approve': 'I approve each creator',
  'ls.s4.approveBody': 'Creators apply with a short pitch. You choose.',
  'ls.s4.niche': 'Their niche',
  'ls.s4.where': 'Where they post',
  'ls.s4.followers': 'At least (followers)',
  'ls.s4.level': 'Minimum level',
  'ls.s4.max': 'Up to (creators)',
  'ls.s4.ends': 'Ends (optional)',
  'ls.s4.any': 'Any',
  'ls.s5.title': 'Where do buyers order?',
  'ls.s5.sub': 'Every creator gets their own link and code either way.',
  'ls.dest.FORM': 'ecomsbd order page',
  'ls.dest.FORM.body': 'A page for this product with an order form. Every order is tracked to the creator by itself.',
  'ls.dest.MESSENGER': 'Your Messenger',
  'ls.dest.MESSENGER.body': "Buyers message your page. They give the creator's code; you add the order with that code.",
  'ls.dest.WHATSAPP': 'Your WhatsApp',
  'ls.dest.WHATSAPP.body': 'Same as Messenger, on WhatsApp.',
  'ls.dest.WEBSITE': 'Your website or Facebook post',
  'ls.dest.WEBSITE.body': "The creator's link opens your page. Buyers use the code; you add the order with it.",
  'ls.recommended': 'Recommended',
  'ls.s5.url': 'Your product link',
  'ls.s5.urlHint': 'A full https:// link, e.g. your product page or the Facebook post.',
  'ls.s6.title': 'Tell creators what to say',
  'ls.s6.sub': 'A clear brief means fewer questions and better posts.',
  'ls.s6.points': 'Three things to say',
  'ls.s6.point': 'Key point {n}',
  'ls.s6.do': 'Do',
  'ls.s6.dont': "Don't",
  'ls.s6.tags': 'Hashtags',
  'ls.s6.langHint': 'Write in English, বাংলা or both: creators see it as you write it.',
  'ls.s7.title': 'Check and publish',
  'ls.s7.sub': 'You can change anything later; creators are told before new terms apply.',
  'ls.s7.listing': 'Listing',
  'ls.s7.product': 'Product',
  'ls.s7.earn': 'Creators earn',
  'ls.s7.discount': 'Buyer discount',
  'ls.s7.join': 'Who can join',
  'ls.s7.order': 'Buyers order on',
  'ls.s7.brief': 'Brief',
  'ls.s7.briefNone': 'Not written yet',
  'ls.s7.briefSome': '{n} key points',
  'ls.s7.verified': 'Your shop is verified. The listing goes live as soon as you publish.',
  'ls.s7.draftOnly': 'Saved as a draft. It goes live once your shop is verified.',
  'ls.s7.finishVerify': 'Finish verification',
  'ls.s7.none': 'None',
  'ls.s7.pctOf': '{rate}% of the sale',
  'ls.s7.perOrder': '{amount} per order',
  'ls.s7.about': ', about {amount}',
  'ls.s7.discountLine': "{pct}% with a creator's code",
  'ls.s7.sellThrough': 'Sell through creators',
  'ls.published': 'Your listing is live.',
  'ls.held': 'Your listing is waiting for a quick check before it goes live.',
  'ls.updated': 'Changes saved.',
  'ls.side.title': 'What creators see',
  'ls.side.openChip': 'Open to all · join instantly',
  'ls.side.applyChip': 'Apply with a short pitch',
  'ls.side.earn': 'You earn ~{amount} per order',
  'ls.side.earnPct': '{rate}% of {price}, paid when the order is delivered',
  'ls.side.earnFixed': 'per delivered order',
  'ls.side.buyer': 'Your buyers pay {price} with your code ({pct}% off).',
  'ls.side.buyerFull': 'Buyers pay the full price.',
  'ls.side.sample': 'Free sample for approved creators',
  'ls.side.verifiedShop': 'verified shop',
  'ls.side.yourShop': 'your shop',
  'ls.side.cost': 'Your cost, clearly',
  'ls.side.costBody': 'Example: if creators sell {n} a month, you pay about {cost} in commission on {sales} of delivered sales. If nothing is delivered, you pay nothing.',
  'ls.side.noPrice': 'Pick a product to see the numbers.',
  'ls.err.goal': 'Pick "Sell my product through creators" to post a commission listing.',
  'ls.err.product': 'Pick a product, or add a new one.',
  'ls.err.noPrice': 'This product has no price. Add its price in Products, or pick another one.',
  'ls.err.tiers': 'Each higher rate needs both numbers: more deliveries and a higher percent than the one before it.',
  'ls.err.name': 'Write the product name (at least 3 letters).',
  'ls.err.price': 'Write the price in taka.',
  'ls.err.category': 'Pick a category.',
  'ls.err.rate': 'Use a commission from 5% to 50%.',
  'ls.err.fixed': 'Use at least ৳30 per order.',
  'ls.err.url': 'Add the full https:// link where buyers order.',
  'ls.err.photo': 'Use JPEG, PNG or WebP photos up to 1 MB.',
  'ls.video.title': 'Add a video (optional)',
  'ls.video.hint': 'One MP4 video, up to 60 seconds and 30 MB. It plays first; your first photo is its cover.',
  'ls.video.pick': 'Choose a video',
  'ls.video.replace': 'Choose another',
  'ls.video.remove': 'Remove the video',
  'ls.video.later': 'The video uploads when you publish or save. It is not kept in the saved draft.',
  'ls.video.sending': 'Uploading the video: {n}%',
  'ls.video.checking': 'Checking the video…',
  'ls.video.err.type': 'This video does not play on every phone. Save it as MP4 (H.264) and try again.',
  'ls.video.err.size': 'The video is larger than 30 MB. Make it shorter or smaller.',
  'ls.video.err.length': 'The video is longer than 60 seconds. Cut it and try again.',
  'ls.video.err.upload': 'The video did not upload. Check your connection and try again, or go on without it.',
  // The seller's listing page (L8).
  'lp.back': '← Deals',
  'lp.copyPage': 'Copy deal page link',
  'lp.copied': 'Link copied ✓',
  'lp.copy': 'Copy link',
  'lp.copiedShort': 'Copied ✓',
  'lp.editListing': 'Edit listing',
  'lp.pause': 'Pause',
  'lp.resume': 'Resume',
  'lp.open': 'Open to all',
  'lp.approval': 'You approve each creator',
  'lp.termsPct': '{rate}% per delivered order',
  'lp.termsFixed': '{amount} per delivered order',
  'lp.termsDiscount': "buyers get {pct}% off with a creator's code",
  'lp.termsOn': 'orders on {dest}',
  'lp.kClicks': 'Link clicks, 30 days',
  'lp.kOrders': 'Orders',
  'lp.kDelivered': 'Delivered',
  'lp.kConv': 'Clicks that became orders',
  'lp.kEarned': 'Commission earned',
  'lp.tabCreators': 'Creators · {n}',
  'lp.tabRequests': 'Requests · {n}',
  'lp.tabPerf': 'Performance',
  'lp.tabTerms': 'Deal terms',
  'lp.colCreator': 'Creator',
  'lp.colCode': 'Code',
  'lp.colLink': 'Their link',
  'lp.colClicks': 'Clicks',
  'lp.colOrders': 'Orders',
  'lp.colDelivered': 'Delivered',
  'lp.colEarned': 'Earned',
  'lp.noCreators': 'No creator has joined yet. Invite a few who fit.',
  'lp.addOrderLine': 'A buyer ordered on Messenger with a code? Add it so the creator gets the sale.',
  'lp.addOrder': 'Add an order with a creator code',
  'lp.noRequests': 'No requests waiting.',
  'lp.approve': 'Approve',
  'lp.decline': 'Decline',
  'lp.match': 'Matches your needs',
  'lp.noMatch': 'Does not match: {what}',
  'lp.perfTitle': 'Orders by week, and how many were delivered',
  'lp.perfWeek': '{o} · {d} delivered',
  'lp.weekOf': 'Week of {date}',
  'lp.best': 'Best time to post: {from} to {to} (most orders came in then, Dhaka time).',
  'lp.bestNone': 'The best time to post shows after 5 orders.',
  'lp.version': 'Version {n}',
  'lp.change.IMPROVEMENT': 'better for creators, applied at once',
  'lp.change.REDUCTION': 'lower for creators, applied after the notice',
  'lp.change.NEUTRAL': 'first version or no change in earnings',
  'lp.noticeRule': "A better deal for creators applies at once. A lower one gives them {days} days' notice first.",
  'lp.noticeNone': 'New terms apply to creators at once, and they are told.',
  'lp.invite': 'Invite more creators',
  'lp.inviteBody': 'Creators who fit this deal, with the reason for each.',
  'lp.inviteGo': 'Find creators',
  'lp.invited': 'Invited',
  'lp.creatorEarns': 'Creators earn ~{amount} per order',
  'lp.pageTitle': 'Deal page',
  'lp.pageBody': "Buyers who open a creator's link get that creator's code.",
  'lp.pageCreator': 'Creator preview →',
  'lp.pageCreator.hint': 'What a creator sees: the earnings, the terms and "Take deal".',
  'lp.pageBuyer': 'Buyer preview →',
  'lp.pageBuyer.hint': 'The order page a buyer gets: product, quantity, price and form. Nothing you type there is sent.',
  'lp.pageWebsite': 'Open your order page →',
  'lp.pageWebsite.hint': 'Buyers order on this page of yours, not on ecomsbd.',
  'lp.pageMESSENGER.hint': 'Buyers order in your Messenger, so there is no order page to preview.',
  'lp.pageWHATSAPP.hint': 'Buyers order on your WhatsApp, so there is no order page to preview.',
  'lp.pageNotLive': 'The deal page is public once the listing is live.',
  'lp.status.ACTIVE': 'Live',
  'lp.status.DRAFT': 'Draft',
  'lp.status.PAUSED': 'Paused',
  'lp.status.PENDING_REVIEW': 'In review',
  'lp.status.ENDED': 'Ended',
  'lp.status.REJECTED': 'Needs changes',
  'lp.cstatus.ACTIVE': 'active',
  'lp.cstatus.PAUSED': 'paused',
  'lp.cstatus.ENDED': 'ended',
  'lp.req.niches': 'niche',
  'lp.req.platforms': 'platform',
  'lp.req.min_followers': 'followers',
  'lp.req.min_level': 'level',
  'lp.open.card': 'Open listing',
  'ld.gone': 'This deal is not here any more',
  'ld.goneBody': 'It may have ended, the shop may have paused it, or the link is not complete. See the deals that are open now.',
  'ld.goneCta': 'See open deals',
  'ld.verifiedShop': '✓ Verified shop',
  'ld.creatorsOn': '{band} creators are on this deal.',
  'ld.briefTitle': 'What the shop wants you to say',
  'ld.do': 'Do',
  'ld.dont': 'Don\'t',
  'ld.tags': 'Hashtags: {tags}',
  'ld.youEarn': 'You earn',
  'ld.perDelivered': 'per delivered order',
  'ld.estimateMark': 'estimate',
  'ld.linePct': '{rate}% of {price}: the price after your buyers\' {pct}% discount with your code.',
  'ld.linePctFull': '{rate}% of the price, {price}.',
  'ld.lineFixed': '{amount} for each delivered order.',
  'ld.lineDelivered': 'Counts when the order is delivered. A return does not count.',
  'ld.lineHold': 'Waits about {days} days in case of a return, then goes on the shop\'s weekly statement. ecomsbd keeps the record.',
  'ld.calcIf': 'If you sell',
  'ld.calcWeek': '{n} a week',
  'ld.calcMonth': 'you would earn about {amount} a month (an estimate: 4 weeks at this rate).',
  'ld.qualify': 'You qualify',
  'ld.qualifyNot': 'Not yet',
  'ld.q.niches': 'Niche: {need}',
  'ld.q.platforms': 'Posts on {need}',
  'ld.q.min_followers': '{need}+ followers (you have {have})',
  'ld.q.min_level': 'Level {need}+ (you are level {have})',
  'ld.q.none': 'This deal is open to every verified creator.',
  'ld.take': 'Take this deal',
  'ld.apply': 'Apply with a short pitch',
  'ld.pitch': 'Your short pitch: why you fit this product',
  'ld.sample': 'Ask for a free sample',
  'ld.openNote': 'Open to all: you start at once and can leave any time.',
  'ld.approvalNote': 'The shop reads your pitch and approves each creator.',
  'ld.in': 'You\'re in. Your link and code are ready.',
  'ld.orderWebsite': 'Buyers order on the shop\'s own page and give your code.',
  'ld.orderChat': 'Buyers order by message and give your code.',
  'ld.orderForm': 'Buyers order on the ecomsbd order page; your link tracks it.',
  'ld.filterNiche': 'Niche',
  'ld.filterEarn': 'You earn at least',
  'ld.filterDiscount': 'With a buyer discount',
  'ld.filterNewShops': 'New shops',
  'ld.filterAll': 'All',
  'ld.filterNone': 'No deals match these filters.',
  'ld.cardEarn': 'You earn ~{amount}',
  'ld.cardDiscount': 'Buyers get {pct}% off',
  'ld.cardCreators': '{band} creators on it',
} as const;

export type ListingsKey = keyof typeof listingsEn;

export const listingsBn: Record<ListingsKey, string> = {
  'ls.title': 'লিস্টিং পোস্ট করুন',
  'ls.editTitle': 'লিস্টিং বদলান',
  'ls.saved': 'খসড়া সংরক্ষিত',
  'ls.savedLocal': 'খসড়া এই ডিভাইসে সংরক্ষিত',
  'ls.saveExit': 'সংরক্ষণ করে বের হোন',
  'ls.next': 'পরের ধাপ',
  'ls.back': 'পেছনে',
  'ls.publish': 'লিস্টিং প্রকাশ করুন',
  'ls.saveDraft': 'খসড়া সংরক্ষণ',
  'ls.saveChanges': 'পরিবর্তন সংরক্ষণ',
  'ls.edit': 'বদলান',
  'ls.step1': 'আপনার কী দরকার',
  'ls.step2': 'পণ্য',
  'ls.step3': 'কমিশন',
  'ls.step4': 'ক্রিয়েটর',
  'ls.step5': 'ক্রেতা কোথায় অর্ডার করবেন',
  'ls.step6': 'ব্রিফ',
  'ls.step7': 'দেখে প্রকাশ করুন',
  'ls.s1.title': 'ক্রিয়েটরদের কাছে আপনার কী দরকার?',
  'ls.s1.sub': 'পরে আরও লিস্টিং দিতে পারবেন। শুরু করতে একটি বেছে নিন।',
  'ls.s1.sell': 'ক্রিয়েটরদের মাধ্যমে আমার পণ্য বিক্রি',
  'ls.s1.sellBody': 'ক্রিয়েটররা নিজের লিংক ও কোড দিয়ে আপনার পণ্য শেয়ার করেন। অর্ডার ডেলিভারি হলেই শুধু কমিশন দেবেন।',
  'ls.s1.content': 'কনটেন্ট বানিয়ে নিন',
  'ls.s1.contentBody': 'ভিডিও, রিলস বা লাইভের জন্য নির্দিষ্ট দাম দিন, অথবা ব্রিফ দিয়ে দর তুলনা করুন।',
  'ls.live': 'চালু',
  'ls.early': 'আর্লি অ্যাক্সেস',
  'ls.s1.contentOpen': 'আপনার শপের জন্য পেইড কনটেন্ট চালু আছে।',
  'ls.s1.contentGo': 'কনটেন্ট ব্রিফ লিখুন',
  'ls.s2.title': 'কোন পণ্য?',
  'ls.s2.sub': 'Workstation লাগবে না। এখানে যোগ করা পণ্য আপনার শপে সংরক্ষিত হয়।',
  'ls.s2.pick': 'পণ্য বেছে নিন',
  'ls.s2.new': 'নতুন পণ্য যোগ করুন',
  'ls.s2.search': 'আপনার পণ্য খুঁজুন',
  'ls.s2.none': 'এখনো কোনো পণ্য নেই। এখানে নতুন একটি যোগ করুন।',
  'ls.s2.name': 'পণ্যের নাম',
  'ls.s2.price': 'দাম (৳)',
  'ls.s2.category': 'ক্যাটাগরি',
  'ls.s2.photos': 'ছবি (সর্বোচ্চ ৬টি)',
  'ls.s2.addPhoto': '+ ছবি যোগ করুন',
  'ls.s2.photoNote': 'সংরক্ষিত খসড়ায় ছবি থাকে না; পরে ফিরে এলে আবার যোগ করুন।',
  'ls.s2.descEn': 'ছোট বিবরণ (English)',
  'ls.s2.descBn': 'ছোট বিবরণ (বাংলা)',
  'ls.s2.stock': 'এই পণ্যের স্টক হিসাব রাখুন',
  'ls.s2.stockHint': 'বন্ধ থাকলে Workstation পণ্যটি দেখায়, স্টক গোনে না। পরে চালু করতে পারবেন।',
  'ls.s3.title': 'ক্রিয়েটররা কত পাবেন?',
  'ls.s3.sub': 'শুধু ডেলিভারি হওয়া অর্ডারের জন্য দেবেন। রিটার্নে কোনো কমিশন নেই।',
  'ls.s3.pct': 'বিক্রির শতাংশ',
  'ls.s3.fixed': 'অর্ডারপ্রতি নির্দিষ্ট টাকা',
  'ls.s3.rate': 'কমিশন',
  'ls.s3.taka': 'ডেলিভারি হওয়া অর্ডারপ্রতি টাকা',
  'ls.s3.discount': 'ক্রিয়েটরের কোডে ক্রেতার ছাড়',
  'ls.s3.discountHint': 'ছাড় থাকলে ক্রেতা কোড ব্যবহার করতে আগ্রহী হন।',
  'ls.s3.samples': 'অনুমোদিত ক্রিয়েটরদের জন্য ফ্রি স্যাম্পল',
  'ls.s3.samplesBody': 'হাতে পণ্য থাকলে ক্রিয়েটররা ভালো ভিডিও বানান। স্যাম্পল সাধারণ অর্ডারের মতো যায়।',
  'ls.s3.more': 'আরও অপশন: নতুন ক্রেতায় বোনাস, বেশি বিক্রিতে বেশি রেট, অর্ডারপ্রতি সীমা',
  'ls.s3.moreBody': 'এখন বা পরে দিন। কোনো পরিবর্তন কার্যকর হওয়ার আগে ক্রিয়েটররা দেখতে পান।',
  'ls.s3.bonus': 'নতুন ক্রেতায় বোনাস (৳)',
  'ls.s3.tierAfter': 'মাসে এতগুলো ডেলিভারির পর বেশি রেট',
  'ls.s3.tierPct': 'বেশি রেট (%)',
  'ls.s3.cap': 'অর্ডারপ্রতি সীমা (৳, ০ = নেই)',
  'ls.s3.nextTier': 'এরপর, মাসে এতগুলো ডেলিভারির পর',
  'ls.s3.kept': 'এগুলো এখানে বদলানো যায় না, তাই আগের মতোই থাকছে: {what}।',
  'ls.effect.checking': 'এই ডিলের ক্রিয়েটরদের জন্য কী বদলাবে, দেখা হচ্ছে…',
  'ls.effect.failed': 'ক্রিয়েটরদের জন্য কী বদলাবে তা দেখা যায়নি। তবু সংরক্ষণ করতে পারেন: ভালো শর্ত সঙ্গে সঙ্গে চালু হয়, কম শর্তে তাঁরা আগে নোটিশ পান।',
  'ls.effect.same': 'ডিলের শর্ত এখন যা আছে তা-ই। সংরক্ষণ করলে কারও শর্ত বদলাবে না।',
  'ls.effect.neutral': 'এতে ক্রিয়েটরদের আয় বদলায় না।',
  'ls.effect.better': 'ক্রিয়েটরদের জন্য এটি ভালো: {what}।',
  'ls.effect.lower': 'ক্রিয়েটরদের জন্য এটি আগের চেয়ে কম: {what}।',
  'ls.effect.alsoBetter': 'এক দিকে ভালোও হয়েছে, তবু পুরো বদলটি কম শর্ত হিসেবে ধরা হয়: {what}।',
  'ls.effect.wait': 'আগের শর্তে থাকা ক্রিয়েটর: {n} জন। তাঁদের এখনই জানানো হবে, {days} দিনের নোটিশ। নতুন শর্ত চালু হবে {date} থেকে, অথবা তাঁরা মেনে নিলে তখনই।',
  'ls.effect.now': 'এই ডিলের ক্রিয়েটরদের জন্য সঙ্গে সঙ্গে চালু হবে: {n} জন।',
  'ls.effect.nobody': 'এই ডিলে এখন এই শর্তে কোনো ক্রিয়েটর নেই। এখন থেকে যাঁরা যোগ দেবেন, তাঁরা নতুন শর্ত পাবেন।',
  'ls.effect.private': 'আলাদা করে ঠিক করা শর্তে থাকা ক্রিয়েটর: {n} জন। তাঁদের শর্ত বদলাবে না।',
  'ls.effect.bounds': 'এই শর্ত মার্কেটপ্লেসের সীমার বাইরে, তাই সংরক্ষণ হবে না। কমিশন, নির্দিষ্ট টাকা, সীমা আর ধাপগুলো দেখুন।',
  'ls.part.commission': 'প্রতি অর্ডারের আয়',
  'ls.part.tiers': 'বেশি বিক্রিতে বেশি রেট',
  'ls.part.cap': 'অর্ডারপ্রতি সীমা',
  'ls.part.bonus': 'নতুন ক্রেতায় বোনাস',
  'ls.part.window': 'ক্লিক কত দিন গোনা হয়',
  'ls.part.hold': 'টাকা কত দিন অপেক্ষায় থাকে',
  'ls.part.scope': 'অর্ডারের কোন পণ্যগুলো ধরা হয়',
  'ls.part.level': 'ক্রিয়েটরের লেভেল',
  'ls.part.districts': 'যেসব জেলা ধরা হয়',
  'ls.part.dates': 'ডিলের মেয়াদ',
  'ls.s4.title': 'কোন ক্রিয়েটররা?',
  'ls.s4.sub': 'শুধু ভেরিফায়েড ক্রিয়েটররা কোনো লিস্টিংয়ে যোগ দিতে পারেন।',
  'ls.s4.open': 'যাঁরা মেলেন, সঙ্গে সঙ্গে',
  'ls.s4.openBody': 'আরও ক্রিয়েটর দ্রুত শুরু করেন। পরে যে কাউকে থামাতে পারবেন।',
  'ls.s4.approve': 'প্রতিটি ক্রিয়েটর আমি অনুমোদন করব',
  'ls.s4.approveBody': 'ক্রিয়েটররা ছোট পিচ দিয়ে আবেদন করেন। আপনি বেছে নেন।',
  'ls.s4.niche': 'তাঁদের বিষয়',
  'ls.s4.where': 'কোথায় পোস্ট করেন',
  'ls.s4.followers': 'কমপক্ষে (ফলোয়ার)',
  'ls.s4.level': 'সর্বনিম্ন লেভেল',
  'ls.s4.max': 'সর্বোচ্চ (ক্রিয়েটর)',
  'ls.s4.ends': 'শেষ হবে (ঐচ্ছিক)',
  'ls.s4.any': 'যেকোনো',
  'ls.s5.title': 'ক্রেতা কোথায় অর্ডার করবেন?',
  'ls.s5.sub': 'যেভাবেই হোক, প্রতিটি ক্রিয়েটর নিজের লিংক ও কোড পান।',
  'ls.dest.FORM': 'ecomsbd অর্ডার পেজ',
  'ls.dest.FORM.body': 'অর্ডার ফর্মসহ এই পণ্যের একটি পেজ। প্রতিটি অর্ডার নিজে থেকেই ক্রিয়েটরের নামে ধরা হয়।',
  'ls.dest.MESSENGER': 'আপনার Messenger',
  'ls.dest.MESSENGER.body': 'ক্রেতা আপনার পেজে মেসেজ দেন ও ক্রিয়েটরের কোড বলেন; আপনি সেই কোড দিয়ে অর্ডার যোগ করেন।',
  'ls.dest.WHATSAPP': 'আপনার WhatsApp',
  'ls.dest.WHATSAPP.body': 'Messenger-এর মতোই, WhatsApp-এ।',
  'ls.dest.WEBSITE': 'আপনার ওয়েবসাইট বা ফেসবুক পোস্ট',
  'ls.dest.WEBSITE.body': 'ক্রিয়েটরের লিংক আপনার পেজ খোলে। ক্রেতা কোড ব্যবহার করেন; আপনি সেই কোড দিয়ে অর্ডার যোগ করেন।',
  'ls.recommended': 'প্রস্তাবিত',
  'ls.s5.url': 'আপনার পণ্যের লিংক',
  'ls.s5.urlHint': 'পুরো https:// লিংক, যেমন পণ্যের পেজ বা ফেসবুক পোস্ট।',
  'ls.s6.title': 'ক্রিয়েটররা কী বলবেন',
  'ls.s6.sub': 'পরিষ্কার ব্রিফ মানে কম প্রশ্ন, ভালো পোস্ট।',
  'ls.s6.points': 'বলার মতো তিনটি কথা',
  'ls.s6.point': 'মূল কথা {n}',
  'ls.s6.do': 'করবেন',
  'ls.s6.dont': 'করবেন না',
  'ls.s6.tags': 'হ্যাশট্যাগ',
  'ls.s6.langHint': 'English, বাংলা বা দুটোতেই লিখুন: ক্রিয়েটররা যেমন লিখবেন তেমনই দেখবেন।',
  'ls.s7.title': 'দেখে প্রকাশ করুন',
  'ls.s7.sub': 'পরে সব বদলাতে পারবেন; নতুন শর্ত চালুর আগে ক্রিয়েটরদের জানানো হয়।',
  'ls.s7.listing': 'লিস্টিং',
  'ls.s7.product': 'পণ্য',
  'ls.s7.earn': 'ক্রিয়েটরের আয়',
  'ls.s7.discount': 'ক্রেতার ছাড়',
  'ls.s7.join': 'কারা যোগ দিতে পারেন',
  'ls.s7.order': 'ক্রেতা অর্ডার করেন',
  'ls.s7.brief': 'ব্রিফ',
  'ls.s7.briefNone': 'এখনো লেখা হয়নি',
  'ls.s7.briefSome': '{n}টি মূল কথা',
  'ls.s7.verified': 'আপনার শপ ভেরিফায়েড। প্রকাশ করলেই লিস্টিং চালু হবে।',
  'ls.s7.draftOnly': 'খসড়া হিসেবে সংরক্ষিত। শপ ভেরিফায়েড হলে চালু হবে।',
  'ls.s7.finishVerify': 'ভেরিফিকেশন শেষ করুন',
  'ls.s7.none': 'নেই',
  'ls.s7.pctOf': 'বিক্রির {rate}%',
  'ls.s7.perOrder': 'অর্ডারপ্রতি {amount}',
  'ls.s7.about': ', প্রায় {amount}',
  'ls.s7.discountLine': 'ক্রিয়েটরের কোডে {pct}%',
  'ls.s7.sellThrough': 'ক্রিয়েটরদের মাধ্যমে বিক্রি',
  'ls.published': 'আপনার লিস্টিং চালু হয়েছে।',
  'ls.held': 'চালুর আগে আপনার লিস্টিং একটি ছোট যাচাইয়ের অপেক্ষায়।',
  'ls.updated': 'পরিবর্তন সংরক্ষিত।',
  'ls.side.title': 'ক্রিয়েটররা যা দেখেন',
  'ls.side.openChip': 'সবার জন্য খোলা · সঙ্গে সঙ্গে যোগ দিন',
  'ls.side.applyChip': 'ছোট পিচ দিয়ে আবেদন',
  'ls.side.earn': 'আপনি পাবেন অর্ডারপ্রতি প্রায় {amount}',
  'ls.side.earnPct': '{price}-এর {rate}%, অর্ডার ডেলিভারি হলে',
  'ls.side.earnFixed': 'ডেলিভারি হওয়া অর্ডারপ্রতি',
  'ls.side.buyer': 'আপনার কোডে ক্রেতা দেবেন {price} ({pct}% ছাড়)।',
  'ls.side.buyerFull': 'ক্রেতা পুরো দাম দেন।',
  'ls.side.sample': 'অনুমোদিত ক্রিয়েটরদের জন্য ফ্রি স্যাম্পল',
  'ls.side.verifiedShop': 'ভেরিফায়েড শপ',
  'ls.side.yourShop': 'আপনার শপ',
  'ls.side.cost': 'আপনার খরচ, পরিষ্কারভাবে',
  'ls.side.costBody': 'উদাহরণ: ক্রিয়েটররা মাসে {n}টি বিক্রি করলে {sales} ডেলিভারি হওয়া বিক্রিতে আপনি প্রায় {cost} কমিশন দেবেন। কিছু ডেলিভারি না হলে কিছুই দেবেন না।',
  'ls.side.noPrice': 'হিসাব দেখতে একটি পণ্য বেছে নিন।',
  'ls.err.goal': 'কমিশন লিস্টিং দিতে "ক্রিয়েটরদের মাধ্যমে আমার পণ্য বিক্রি" বেছে নিন।',
  'ls.err.product': 'একটি পণ্য বেছে নিন, অথবা নতুন যোগ করুন।',
  'ls.err.noPrice': 'এই পণ্যের দাম দেওয়া নেই। পণ্যের পাতায় দাম দিন, অথবা অন্য পণ্য বেছে নিন।',
  'ls.err.tiers': 'বেশি রেটের প্রতিটি ধাপে দুটি সংখ্যাই লাগবে: আগের ধাপের চেয়ে বেশি ডেলিভারি আর বেশি শতাংশ।',
  'ls.err.name': 'পণ্যের নাম লিখুন (কমপক্ষে ৩ অক্ষর)।',
  'ls.err.price': 'দাম টাকায় লিখুন।',
  'ls.err.category': 'একটি ক্যাটাগরি বেছে নিন।',
  'ls.err.rate': '৫% থেকে ৫০% কমিশন দিন।',
  'ls.err.fixed': 'অর্ডারপ্রতি কমপক্ষে ৳৩০ দিন।',
  'ls.err.url': 'ক্রেতা যেখানে অর্ডার করবেন তার পুরো https:// লিংক দিন।',
  'ls.err.photo': '১ MB পর্যন্ত JPEG, PNG বা WebP ছবি দিন।',
  'ls.video.title': 'ভিডিও যোগ করুন (না দিলেও চলবে)',
  'ls.video.hint': 'একটি MP4 ভিডিও, সর্বোচ্চ ৬০ সেকেন্ড ও ৩০ MB। এটি সবার আগে দেখাবে; প্রথম ছবিটি হবে এর কভার।',
  'ls.video.pick': 'ভিডিও বেছে নিন',
  'ls.video.replace': 'অন্য ভিডিও দিন',
  'ls.video.remove': 'ভিডিও সরিয়ে দিন',
  'ls.video.later': 'প্রকাশ বা সংরক্ষণ করলে ভিডিও আপলোড হবে। সংরক্ষিত খসড়ায় ভিডিও থাকে না।',
  'ls.video.sending': 'ভিডিও আপলোড হচ্ছে: {n}%',
  'ls.video.checking': 'ভিডিও দেখা হচ্ছে…',
  'ls.video.err.type': 'এই ভিডিও সব ফোনে চলে না। MP4 (H.264) করে আবার দিন।',
  'ls.video.err.size': 'ভিডিওটি ৩০ MB-এর বেশি। ছোট করে আবার দিন।',
  'ls.video.err.length': 'ভিডিওটি ৬০ সেকেন্ডের বেশি। কেটে আবার দিন।',
  'ls.video.err.upload': 'ভিডিও আপলোড হয়নি। ইন্টারনেট দেখে আবার চেষ্টা করুন, অথবা ভিডিও ছাড়া এগিয়ে যান।',
  'lp.back': '← ডিল',
  'lp.copyPage': 'ডিল পেজের লিংক কপি করুন',
  'lp.copied': 'লিংক কপি হয়েছে ✓',
  'lp.copy': 'লিংক কপি',
  'lp.copiedShort': 'কপি হয়েছে ✓',
  'lp.editListing': 'লিস্টিং বদলান',
  'lp.pause': 'থামান',
  'lp.resume': 'আবার চালু',
  'lp.open': 'সবার জন্য খোলা',
  'lp.approval': 'প্রতিটি ক্রিয়েটর আপনি অনুমোদন করেন',
  'lp.termsPct': 'ডেলিভারি হওয়া অর্ডারপ্রতি {rate}%',
  'lp.termsFixed': 'ডেলিভারি হওয়া অর্ডারপ্রতি {amount}',
  'lp.termsDiscount': 'ক্রিয়েটরের কোডে ক্রেতা {pct}% ছাড় পান',
  'lp.termsOn': 'অর্ডার হয় {dest}-এ',
  'lp.kClicks': 'লিংক ক্লিক, ৩০ দিন',
  'lp.kOrders': 'অর্ডার',
  'lp.kDelivered': 'ডেলিভারি',
  'lp.kConv': 'ক্লিক থেকে অর্ডার',
  'lp.kEarned': 'কমিশন হয়েছে',
  'lp.tabCreators': 'ক্রিয়েটর · {n}',
  'lp.tabRequests': 'অনুরোধ · {n}',
  'lp.tabPerf': 'পারফরম্যান্স',
  'lp.tabTerms': 'ডিলের শর্ত',
  'lp.colCreator': 'ক্রিয়েটর',
  'lp.colCode': 'কোড',
  'lp.colLink': 'তাঁদের লিংক',
  'lp.colClicks': 'ক্লিক',
  'lp.colOrders': 'অর্ডার',
  'lp.colDelivered': 'ডেলিভারি',
  'lp.colEarned': 'আয়',
  'lp.noCreators': 'এখনো কোনো ক্রিয়েটর যোগ দেননি। মানানসই কয়েকজনকে আমন্ত্রণ জানান।',
  'lp.addOrderLine': 'ক্রেতা কোড দিয়ে Messenger-এ অর্ডার করেছেন? যোগ করুন, যাতে ক্রিয়েটর বিক্রিটি পান।',
  'lp.addOrder': 'ক্রিয়েটর কোড দিয়ে অর্ডার যোগ করুন',
  'lp.noRequests': 'কোনো অনুরোধ অপেক্ষায় নেই।',
  'lp.approve': 'অনুমোদন',
  'lp.decline': 'বাতিল',
  'lp.match': 'আপনার চাহিদার সঙ্গে মেলে',
  'lp.noMatch': 'মেলে না: {what}',
  'lp.perfTitle': 'সপ্তাহভিত্তিক অর্ডার, আর কতগুলো ডেলিভারি হয়েছে',
  'lp.perfWeek': '{o} · {d} ডেলিভারি',
  'lp.weekOf': '{date}-এর সপ্তাহ',
  'lp.best': 'পোস্টের সেরা সময়: {from} থেকে {to} (তখনই সবচেয়ে বেশি অর্ডার এসেছে, ঢাকা সময়)।',
  'lp.bestNone': '৫টি অর্ডারের পর পোস্টের সেরা সময় দেখাবে।',
  'lp.version': 'ভার্সন {n}',
  'lp.change.IMPROVEMENT': 'ক্রিয়েটরদের জন্য ভালো, সঙ্গে সঙ্গে চালু',
  'lp.change.REDUCTION': 'ক্রিয়েটরদের জন্য কম, নোটিশের পর চালু',
  'lp.change.NEUTRAL': 'প্রথম ভার্সন বা আয়ে পরিবর্তন নেই',
  'lp.noticeRule': 'ক্রিয়েটরদের জন্য ভালো শর্ত সঙ্গে সঙ্গে চালু হয়। কম শর্তে তাঁরা আগে {days} দিনের নোটিশ পান।',
  'lp.noticeNone': 'নতুন শর্ত সঙ্গে সঙ্গে চালু হয়, আর ক্রিয়েটরদের জানানো হয়।',
  'lp.invite': 'আরও ক্রিয়েটর আমন্ত্রণ',
  'lp.inviteBody': 'এই ডিলে মানানসই ক্রিয়েটর, প্রত্যেকের কারণসহ।',
  'lp.inviteGo': 'ক্রিয়েটর খুঁজুন',
  'lp.invited': 'আমন্ত্রিত',
  'lp.creatorEarns': 'ক্রিয়েটর প্রতি অর্ডারে ~{amount} পাবেন',
  'lp.pageTitle': 'ডিল পেজ',
  'lp.pageBody': 'ক্রিয়েটরের লিংক খুললে ক্রেতা সেই ক্রিয়েটরের কোড পান।',
  'lp.pageCreator': 'ক্রিয়েটর প্রিভিউ →',
  'lp.pageCreator.hint': 'ক্রিয়েটর যা দেখেন: আয়, শর্ত আর "ডিল নিন"।',
  'lp.pageBuyer': 'ক্রেতা প্রিভিউ →',
  'lp.pageBuyer.hint': 'ক্রেতা যে অর্ডার পেজ পান: পণ্য, পরিমাণ, দাম আর ফর্ম। সেখানে যা লিখবেন, কিছুই পাঠানো হয় না।',
  'lp.pageWebsite': 'আপনার অর্ডার পেজ খুলুন →',
  'lp.pageWebsite.hint': 'ক্রেতা আপনার এই পেজে অর্ডার করেন, ecomsbd-তে নয়।',
  'lp.pageMESSENGER.hint': 'ক্রেতা আপনার Messenger-এ অর্ডার করেন, তাই দেখার মতো অর্ডার পেজ নেই।',
  'lp.pageWHATSAPP.hint': 'ক্রেতা আপনার WhatsApp-এ অর্ডার করেন, তাই দেখার মতো অর্ডার পেজ নেই।',
  'lp.pageNotLive': 'লিস্টিং চালু হলে ডিল পেজ সবার জন্য খোলে।',
  'lp.status.ACTIVE': 'চালু',
  'lp.status.DRAFT': 'খসড়া',
  'lp.status.PAUSED': 'থামানো',
  'lp.status.PENDING_REVIEW': 'যাচাই চলছে',
  'lp.status.ENDED': 'শেষ',
  'lp.status.REJECTED': 'পরিবর্তন দরকার',
  'lp.cstatus.ACTIVE': 'সক্রিয়',
  'lp.cstatus.PAUSED': 'থামানো',
  'lp.cstatus.ENDED': 'শেষ',
  'lp.req.niches': 'বিষয়',
  'lp.req.platforms': 'প্ল্যাটফর্ম',
  'lp.req.min_followers': 'ফলোয়ার',
  'lp.req.min_level': 'লেভেল',
  'lp.open.card': 'লিস্টিং খুলুন',
  'ld.gone': 'এই ডিলটি আর নেই',
  'ld.goneBody': 'ডিলটি হয়তো শেষ হয়ে গেছে, দোকান এটি থামিয়ে রেখেছে, অথবা লিংকটি পুরো নয়। এখন যেসব ডিল চালু আছে সেগুলো দেখুন।',
  'ld.goneCta': 'চালু ডিল দেখুন',
  'ld.verifiedShop': '✓ ভেরিফায়েড শপ',
  'ld.creatorsOn': '{band} ক্রিয়েটর এই ডিলে আছেন।',
  'ld.briefTitle': 'শপ আপনাকে যা বলতে বলছে',
  'ld.do': 'করবেন',
  'ld.dont': 'করবেন না',
  'ld.tags': 'হ্যাশট্যাগ: {tags}',
  'ld.youEarn': 'আপনি পাবেন',
  'ld.perDelivered': 'ডেলিভারি হওয়া অর্ডারপ্রতি',
  'ld.estimateMark': 'আনুমানিক',
  'ld.linePct': '{price}-এর {rate}%: আপনার কোডে ক্রেতার {pct}% ছাড়ের পরের দাম।',
  'ld.linePctFull': 'দামের {rate}%, {price}।',
  'ld.lineFixed': 'প্রতিটি ডেলিভারি হওয়া অর্ডারে {amount}।',
  'ld.lineDelivered': 'অর্ডার ডেলিভারি হলে গোনা হয়। রিটার্ন হলে গোনা হয় না।',
  'ld.lineHold': 'রিটার্নের জন্য প্রায় {days} দিন অপেক্ষা, তারপর শপের সাপ্তাহিক স্টেটমেন্টে যায়। হিসাব রাখে ecomsbd।',
  'ld.calcIf': 'যদি বিক্রি করেন',
  'ld.calcWeek': 'সপ্তাহে {n}টি',
  'ld.calcMonth': 'মাসে প্রায় {amount} পাবেন (আনুমানিক: এই হারে ৪ সপ্তাহ)।',
  'ld.qualify': 'আপনি যোগ্য',
  'ld.qualifyNot': 'এখনো নয়',
  'ld.q.niches': 'বিষয়: {need}',
  'ld.q.platforms': '{need}-এ পোস্ট করেন',
  'ld.q.min_followers': '{need}+ ফলোয়ার (আপনার {have})',
  'ld.q.min_level': 'লেভেল {need}+ (আপনি লেভেল {have})',
  'ld.q.none': 'এই ডিল সব ভেরিফায়েড ক্রিয়েটরের জন্য খোলা।',
  'ld.take': 'এই ডিল নিন',
  'ld.apply': 'ছোট পিচ দিয়ে আবেদন',
  'ld.pitch': 'আপনার ছোট পিচ: এই পণ্যে আপনি কেন মানানসই',
  'ld.sample': 'ফ্রি স্যাম্পল চান',
  'ld.openNote': 'সবার জন্য খোলা: সঙ্গে সঙ্গে শুরু করুন, যেকোনো সময় ছাড়তে পারবেন।',
  'ld.approvalNote': 'শপ আপনার পিচ পড়ে প্রতিটি ক্রিয়েটর অনুমোদন করে।',
  'ld.in': 'আপনি যুক্ত হয়েছেন। আপনার লিংক ও কোড তৈরি।',
  'ld.orderWebsite': 'ক্রেতা শপের নিজের পেজে অর্ডার করে আপনার কোড দেন।',
  'ld.orderChat': 'ক্রেতা মেসেজে অর্ডার করে আপনার কোড দেন।',
  'ld.orderForm': 'ক্রেতা ecomsbd অর্ডার পেজে অর্ডার করেন; আপনার লিংক তা ধরে রাখে।',
  'ld.filterNiche': 'বিষয়',
  'ld.filterEarn': 'কমপক্ষে আয়',
  'ld.filterDiscount': 'ক্রেতার ছাড়সহ',
  'ld.filterNewShops': 'নতুন শপ',
  'ld.filterAll': 'সব',
  'ld.filterNone': 'এই ফিল্টারে কোনো ডিল নেই।',
  'ld.cardEarn': 'আপনি পাবেন ~{amount}',
  'ld.cardDiscount': 'ক্রেতা পান {pct}% ছাড়',
  'ld.cardCreators': '{band} ক্রিয়েটর আছেন',
};
