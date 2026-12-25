/**
 * Listings (LISTINGS_PROMPT.md, L1–L12): the "Post a listing" wizard, the
 * seller's listing page and the creator's deal page. Pure helpers and the
 * strings (EN + BN) only: the screens live in `components/listings/`.
 *
 * Every number a screen shows is either real (from the API) or an estimate
 * that says so (L12).
 */

import { toBnDigits } from './digits.ts';
import type { ListingView, Terms } from './market';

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
}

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
    return merged;
  } catch {
    return null;
  }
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

/** The price a buyer pays with a creator's code. */
export function buyerPricePaisa(pricePaisa: number, discountPct: number): number {
  return Math.round(pricePaisa * (1 - clampInt(discountPct, 0, 30) / 100));
}

/**
 * What a creator earns per delivered order (an estimate: the real figure uses
 * the delivered order's own price). Percent of the discounted price, or fixed;
 * a cap lowers it.
 */
export function earnPerOrderPaisa(d: Pick<ListingDraft, 'basis' | 'ratePct' | 'fixedTaka' | 'discountPct' | 'capTaka'>, pricePaisa: number): number {
  const base =
    d.basis === 'FIXED'
      ? Math.round(d.fixedTaka * 100)
      : Math.floor((buyerPricePaisa(pricePaisa, d.discountPct) * clampInt(d.ratePct, 0, 100)) / 100);
  return d.capTaka > 0 ? Math.min(base, Math.round(d.capTaka * 100)) : base;
}

/** The same from saved terms (deal cards, the creator page). */
export function earnFromTerms(terms: Terms | null | undefined, pricePaisa: number): number {
  if (!terms) return 0;
  const discount = Number(terms.customer_discount_bps ?? 0) / 100;
  const cap = terms.cap_paisa_per_order == null ? 0 : Number(terms.cap_paisa_per_order) / 100;
  return earnPerOrderPaisa(
    {
      basis: terms.basis === 'FIXED' ? 'FIXED' : 'PERCENT',
      ratePct: Number(terms.rate_bps ?? 0) / 100,
      fixedTaka: Number(terms.fixed_paisa_per_unit ?? 0) / 100,
      discountPct: discount,
      capTaka: cap,
    },
    pricePaisa,
  );
}

/** The example on "Your cost, clearly": 20 delivered a month (labelled as an example). */
export const EXAMPLE_MONTHLY_SALES = 20;

// -------------------------------------------------------- draft → payloads ---

export function termsPayload(d: ListingDraft): Record<string, unknown> {
  const terms: Record<string, unknown> = {
    basis: d.basis,
    customer_discount_bps: clampInt(d.discountPct, 0, 30) * 100,
    samples_allowed: d.samples,
  };
  if (d.basis === 'PERCENT') terms.rate_bps = clampInt(d.ratePct, 1, 100) * 100;
  else terms.fixed_paisa_per_unit = Math.round(Math.max(0, d.fixedTaka) * 100);
  if (d.bonusTaka > 0) terms.new_customer_bonus_paisa = Math.round(d.bonusTaka * 100);
  if (d.capTaka > 0) terms.cap_paisa_per_order = Math.round(d.capTaka * 100);
  if (d.basis === 'PERCENT' && d.tierAfter > 0 && d.tierPct > d.ratePct) {
    terms.tiers = [{ min_delivered_in_month: clampInt(d.tierAfter, 1, 100000), rate_bps: clampInt(d.tierPct, 1, 100) * 100 }];
  }
  return terms;
}

export function requirementsPayload(d: ListingDraft): Requirements {
  const rule: Requirements = {
    niches: [...d.niches],
    platforms: [...d.platforms],
    min_followers: Math.max(0, Math.round(d.minFollowers)),
  };
  if (d.minLevel > 1) rule.min_level = clampInt(d.minLevel, 1, 4);
  return rule;
}

export function briefPayload(d: ListingDraft): Brief | null {
  const points = d.points.map((p) => p.trim()).filter(Boolean);
  const hashtags = d.hashtags
    .split(/[\s,]+/)
    .map((tag) => tag.replace(/^#+/, '').trim())
    .filter(Boolean)
    .map((tag) => `#${tag}`);
  if (!points.length && !d.doText.trim() && !d.dontText.trim() && !hashtags.length) return null;
  return { points, do: d.doText.trim() || null, dont: d.dontText.trim() || null, hashtags };
}

/** PATCH body for everything after the product. */
export function listingPatch(d: ListingDraft): Record<string, unknown> {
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

/** The step a draft must go back to before publishing, or null when it is complete. */
export function firstProblem(d: ListingDraft): { step: number; key: ListingsKey } | null {
  if (d.goal !== 'sell') return { step: 1, key: 'ls.err.goal' };
  if (d.productMode === 'pick' && !d.productId) return { step: 2, key: 'ls.err.product' };
  if (d.productMode === 'new') {
    if (d.newName.trim().length < 3) return { step: 2, key: 'ls.err.name' };
    if (takaToPaisa(d.newPrice) <= 0) return { step: 2, key: 'ls.err.price' };
    if (!d.newCategory) return { step: 2, key: 'ls.err.category' };
  }
  if (d.basis === 'PERCENT' && (d.ratePct < 5 || d.ratePct > 50)) return { step: 3, key: 'ls.err.rate' };
  if (d.basis === 'FIXED' && d.fixedTaka < 30) return { step: 3, key: 'ls.err.fixed' };
  if (d.destination === 'WEBSITE' && !httpsUrlOk(d.destinationUrl)) return { step: 5, key: 'ls.err.url' };
  return null;
}

/** A saved listing back into a draft (the edit screen, L11). */
export function draftFromListing(listing: ListingView & Record<string, unknown>): ListingDraft {
  const d = emptyDraft();
  const terms = (listing.terms ?? {}) as Record<string, unknown>;
  const rule = (listing.auto_approve ?? {}) as Requirements;
  const brief = (listing.brief ?? null) as Brief | null;
  const tiers = Array.isArray(terms.tiers) ? (terms.tiers as { min_delivered_in_month: number; rate_bps: number }[]) : [];
  return {
    ...d,
    step: 3,
    productMode: 'pick',
    productId: listing.product_id,
    productName: listing.title_en,
    productPricePaisa: listing.display_price_paisa,
    basis: terms.basis === 'FIXED' ? 'FIXED' : 'PERCENT',
    ratePct: terms.rate_bps ? Number(terms.rate_bps) / 100 : d.ratePct,
    fixedTaka: terms.fixed_paisa_per_unit ? Number(terms.fixed_paisa_per_unit) / 100 : d.fixedTaka,
    discountPct: Number(terms.customer_discount_bps ?? 0) / 100,
    samples: Boolean(terms.samples_allowed),
    bonusTaka: Number(terms.new_customer_bonus_paisa ?? 0) / 100,
    capTaka: terms.cap_paisa_per_order ? Number(terms.cap_paisa_per_order) / 100 : 0,
    tierAfter: tiers[0]?.min_delivered_in_month ?? 0,
    tierPct: tiers[0] ? tiers[0].rate_bps / 100 : 0,
    join: listing.deal_mode === 'APPROVAL' ? 'APPROVAL' : 'OPEN',
    niches: rule.niches ?? [],
    platforms: rule.platforms ?? [],
    minFollowers: rule.min_followers ?? 0,
    minLevel: rule.min_level ?? 1,
    maxCreators: (listing.max_creators as number | null) ?? null,
    endsAt: typeof listing.ends_at === 'string' ? listing.ends_at.slice(0, 10) : '',
    destination: (listing.destination as Destination) ?? 'FORM',
    destinationUrl: (listing.destination_url as string | null) ?? '',
    points: [brief?.points[0] ?? '', brief?.points[1] ?? '', brief?.points[2] ?? ''],
    doText: brief?.do ?? '',
    dontText: brief?.dont ?? '',
    hashtags: (brief?.hashtags ?? []).join(' '),
    listingId: listing.id,
  };
}

/**
 * L11: how a terms edit reaches creators. Better (or equal) applies now; lower
 * waits the notice period. Compared on the creator's earning per order.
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
  'ls.s3.editNote': 'Creators already on this deal: a better deal applies to them at once; a lower one applies after {days} days of notice.',
  'ls.s3.editBetter': 'This change is better for creators: it applies at once.',
  'ls.s3.editLower': 'This change lowers what creators earn: they get {days} days of notice first.',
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
  'lp.invite': 'Invite more creators',
  'lp.inviteBody': 'Creators who fit this deal, with the reason for each.',
  'lp.inviteGo': 'Find creators',
  'lp.invited': 'Invited',
  'lp.creatorEarns': 'Creators earn ~{amount} per order',
  'lp.pageTitle': 'Deal page',
  'lp.pageBody': "Buyers who open a creator's link get that creator's code.",
  'lp.pageOpen': 'Open it as a buyer →',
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
  'ls.s3.editNote': 'যাঁরা আগেই এই ডিলে আছেন: ভালো শর্ত সঙ্গে সঙ্গে চালু হয়; কম শর্ত {days} দিনের নোটিশের পর।',
  'ls.s3.editBetter': 'এই পরিবর্তন ক্রিয়েটরদের জন্য ভালো: সঙ্গে সঙ্গে চালু হবে।',
  'ls.s3.editLower': 'এতে ক্রিয়েটরদের আয় কমে: তাঁরা আগে {days} দিনের নোটিশ পাবেন।',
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
  'lp.invite': 'আরও ক্রিয়েটর আমন্ত্রণ',
  'lp.inviteBody': 'এই ডিলে মানানসই ক্রিয়েটর, প্রত্যেকের কারণসহ।',
  'lp.inviteGo': 'ক্রিয়েটর খুঁজুন',
  'lp.invited': 'আমন্ত্রিত',
  'lp.creatorEarns': 'ক্রিয়েটর প্রতি অর্ডারে ~{amount} পাবেন',
  'lp.pageTitle': 'ডিল পেজ',
  'lp.pageBody': 'ক্রিয়েটরের লিংক খুললে ক্রেতা সেই ক্রিয়েটরের কোড পান।',
  'lp.pageOpen': 'ক্রেতা হিসেবে খুলুন →',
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
