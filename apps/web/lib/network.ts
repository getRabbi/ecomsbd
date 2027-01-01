/**
 * The public ecomsbd Network on ecomsbd.com (V5 WP-M1.4): deals, deal pages,
 * creator storefronts, seller pages and the creator landing page.
 *
 * Pure helpers and copy only: the pages fetch through `network-api.ts`. Every
 * figure comes from the public API's projections; nothing private exists to
 * show (no cost, margin, customer or payout data reaches these pages).
 */

import { writeHundredths } from './numbers.ts';

export type NetLocale = 'en' | 'bn';

export const SITE = 'https://ecomsbd.com';
export const APP = 'https://app.ecomsbd.com';

export interface Commission {
  basis?: 'PERCENT' | 'FIXED' | null;
  rate_bps?: number | null;
  fixed_paisa_per_unit?: number | null;
  per_delivered_paisa?: number;
  customer_discount_bps?: number;
  attribution_window_days?: number | null;
  samples_allowed?: boolean;
  min_level?: number;
}

export interface DealCard {
  slug: string;
  title_en: string;
  title_bn: string | null;
  category: string;
  tags: string[];
  display_price_paisa: number;
  per_delivered_paisa: number;
  commission: Commission;
  image_urls: string[];
  /** Set when the deal has a video; its link comes with the one deal. */
  video_seconds?: number | null;
  seller_name: string;
  seller_slug: string | null;
  badges: string[];
  creators_earning_band: string | null;
  deal_mode: string;
  published_at: string | null;
}

export interface DealDetail extends DealCard {
  video_url?: string | null;
  /** Opened with a test shop's preview link. */
  test_shop?: boolean;
  description_en: string | null;
  description_bn: string | null;
  similar: DealCard[];
}

export interface DealPage {
  items: DealCard[];
  next_cursor: string | null;
}

export interface Category {
  slug: string;
  name_en: string;
  name_bn: string;
}

export interface Storefront {
  handle: string;
  display_name: string;
  bio_en: string | null;
  bio_bn: string | null;
  avatar_urls: string[];
  niches: string[];
  links: { platform: string; url: string }[];
  level: number;
  delivered_band: string | null;
  rating: string | null;
  /** Each item carries the creator's link code: its Order button is `/go/{code}`. */
  items: (DealCard & { order_code?: string | null })[];
  /** V6 (§3.1): `null` while hires are off for the creator; absent on an older API. */
  channel?: import('./channel').ChannelProfile | null;
  /** Their intro video, while there is one to show (absent on an older API). */
  intro?: { youtube_id: string } | null;
}

export interface SellerPage {
  slug: string;
  name: string;
  badges: string[];
  delivered_band: string | null;
  deals: DealCard[];
}

/** `/deals` → `/bn/deals` and back. */
export function localPath(path: string, locale: NetLocale): string {
  return locale === 'bn' ? `/bn${path}` : path;
}

export function title(deal: Pick<DealCard, 'title_en' | 'title_bn'>, locale: NetLocale): string {
  return locale === 'bn' && deal.title_bn ? deal.title_bn : deal.title_en;
}

/** `৳1,200` / `৳১,২০০`; paisa only when there are some (same rule as `money.ts`). */
export function money(paisa: number, locale: NetLocale): string {
  const whole = Math.trunc(Math.abs(paisa) / 100);
  const fraction = Math.abs(paisa) % 100;
  const grouped = new Intl.NumberFormat(locale === 'bn' ? 'bn-BD' : 'en-BD').format(whole);
  const tail = fraction ? `.${String(fraction).padStart(2, '0')}` : '';
  return `${paisa < 0 ? '-' : ''}৳${grouped}${locale === 'bn' ? toBangla(tail) : tail}`;
}

/** "৳120 / delivered order". */
export function perDelivered(deal: Pick<DealCard, 'per_delivered_paisa'>, locale: NetLocale): string {
  return `${money(deal.per_delivered_paisa, locale)} ${copy[locale].perDelivered}`;
}

/** The studio's take flow, through sign-in when needed. */
export function takeHref(slug: string, locale: NetLocale): string {
  return `${APP}/studio/deals/${encodeURIComponent(slug)}?take=1&lang=${locale}`;
}

/** Simulator rows: what a creator earns at a few delivered counts. */
export function simulate(perDeliveredPaisa: number, counts: number[] = [5, 10, 25, 50]): { delivered: number; earn: number }[] {
  return counts.map((delivered) => ({ delivered, earn: perDeliveredPaisa * delivered }));
}

/** The deal's terms in plain words, one line each. */
export function plainTerms(commission: Commission, locale: NetLocale): string[] {
  const c = copy[locale];
  const lines: string[] = [];
  if (commission.basis === 'FIXED' && commission.fixed_paisa_per_unit) {
    lines.push(fill(c.termFixed, { amount: money(commission.fixed_paisa_per_unit, locale) }));
  } else if (commission.rate_bps) {
    lines.push(fill(c.termPercent, { rate: percent(commission.rate_bps, locale) }));
  }
  lines.push(c.termDelivered);
  if (commission.attribution_window_days) {
    lines.push(fill(c.termWindow, { days: number(commission.attribution_window_days, locale) }));
  }
  if (commission.customer_discount_bps) {
    lines.push(fill(c.termDiscount, { rate: percent(commission.customer_discount_bps, locale) }));
  }
  if (commission.samples_allowed) {
    lines.push(c.termSamples);
  }
  if (commission.min_level && commission.min_level > 1) {
    lines.push(fill(c.termLevel, { level: number(commission.min_level, locale) }));
  }
  return lines;
}

export function percent(bps: number, locale: NetLocale): string {
  const text = writeHundredths(bps);
  return `${locale === 'bn' ? toBangla(text) : text}%`;
}

export function number(value: number, locale: NetLocale): string {
  return locale === 'bn' ? toBangla(String(value)) : String(value);
}

export function toBangla(text: string): string {
  return text.replace(/[0-9]/g, (d) => '০১২৩৪৫৬৭৮৯'[Number(d)] ?? d);
}

export function fill(template: string, values: Record<string, string>): string {
  return template.replace(/\{(\w+)\}/g, (_m, key: string) => values[key] ?? '');
}

/** schema.org `Product` for a deal page (no private field exists to leak). */
export function productJsonLd(deal: DealDetail, locale: NetLocale): Record<string, unknown> {
  return {
    '@context': 'https://schema.org',
    '@type': 'Product',
    name: title(deal, locale),
    description: (locale === 'bn' ? deal.description_bn : deal.description_en) ?? undefined,
    image: deal.image_urls.length ? deal.image_urls : undefined,
    category: deal.category,
    brand: { '@type': 'Brand', name: deal.seller_name },
    offers: {
      '@type': 'Offer',
      priceCurrency: 'BDT',
      price: (deal.display_price_paisa / 100).toFixed(2),
      availability: 'https://schema.org/InStock',
      url: `${SITE}${localPath(`/deals/${deal.slug}`, locale)}`,
    },
  };
}

/** Query string for the deals list, without empty values. */
export function dealsQuery(params: Record<string, string | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value) search.set(key, value);
  }
  const text = search.toString();
  return text ? `?${text}` : '';
}

interface NetCopy {
  network: string;
  deals: string;
  earn: string;
  forSellers: string;
  dealsTitle: string;
  dealsSub: string;
  search: string;
  searchPlaceholder: string;
  all: string;
  sortRecommended: string;
  sortNew: string;
  sortCommission: string;
  perDelivered: string;
  creatorsEarning: string;
  takeDeal: string;
  loadMore: string;
  empty: string;
  gone: string;
  creatorGone: string;
  shopGone: string;
  testShop: string;
  unavailable: string;
  by: string;
  price: string;
  terms: string;
  termPercent: string;
  termFixed: string;
  termDelivered: string;
  termWindow: string;
  termDiscount: string;
  termSamples: string;
  termLevel: string;
  simulator: string;
  simulatorRow: string;
  kitLocked: string;
  similar: string;
  level: string;
  storefrontEmpty: string;
  /** Over a creator's intro video. */
  meet: string;
  order: string;
  useCode: string;
  orderTitle: string;
  orderName: string;
  orderPhone: string;
  orderAddress: string;
  orderDistrict: string;
  orderQty: string;
  orderQtyWrong: string;
  orderSummary: string;
  orderNote: string;
  orderSend: string;
  orderDone: string;
  orderPreview: string;
  orderPreviewDone: string;
  orderFailed: string;
  sellerDeals: string;
  language: string;
  notFound: string;
}

export const copy: Record<NetLocale, NetCopy> = {
  en: {
    network: 'ecomsbd Network',
    deals: 'Deals',
    earn: 'Earn as a creator',
    forSellers: 'For sellers',
    dealsTitle: 'Deals from Bangladeshi sellers',
    dealsSub: 'Promote products you like and earn on every delivered order.',
    search: 'Search',
    searchPlaceholder: 'panjabi, saree, earbuds…',
    all: 'All',
    sortRecommended: 'Recommended',
    sortNew: 'New',
    sortCommission: 'Highest commission',
    perDelivered: '/ delivered order',
    creatorsEarning: '{band} creators earning',
    takeDeal: 'Take deal',
    loadMore: 'Load more',
    empty: 'No deals match yet. Try another category.',
    gone: 'This deal is not available now.',
    creatorGone: 'This creator page is not available',
    shopGone: 'This shop page is not available',
    testShop: 'Test shop. Only people with this link see this page, for one hour. Nothing here is for sale.',
    unavailable: 'Deals are not available right now. Please try again shortly.',
    by: 'by {seller}',
    price: 'Price',
    terms: 'Terms in plain words',
    termPercent: 'You earn {rate} of the product price.',
    termFixed: 'You earn {amount} for each item.',
    termDelivered: 'Only delivered orders pay. Returns and cancellations do not.',
    termWindow: 'An order counts if it comes within {days} days of a click on your link.',
    termDiscount: 'Your followers get {rate} off with your code.',
    termSamples: 'You can ask for a free sample.',
    termLevel: 'Open to creators from level {level}.',
    simulator: 'What you could earn',
    simulatorRow: '{delivered} delivered = {earn}',
    kitLocked: 'Captions, hooks and a video script unlock when you take the deal.',
    similar: 'Similar deals',
    level: 'Level {level}',
    storefrontEmpty: 'No products here yet.',
    meet: 'Meet {name}',
    order: 'Order',
    useCode: 'Tell the seller this code when you order: {code}',
    orderTitle: 'Order this product',
    orderName: 'Your name',
    orderPhone: 'Mobile number',
    orderAddress: 'Full address',
    orderDistrict: 'District',
    orderQty: 'Quantity',
    orderQtyWrong: 'Write a whole number from {min} to {max}.',
    orderSummary: '{qty} × {price} = {total}, before delivery. The seller confirms the final amount.',
    orderNote: 'Note (optional)',
    orderSend: 'Place order (cash on delivery)',
    orderDone: 'Thank you! The seller will call you to confirm the order.',
    orderPreview: 'Buyer preview. This is the page your buyers get. The form sends nothing and no order is made.',
    orderPreviewDone: 'The form works. This is a preview: nothing was sent and no order was made.',
    orderFailed: 'Could not send the order. Check the fields and try again.',
    sellerDeals: 'Deals from this seller',
    language: 'বাংলা',
    notFound: 'This page does not exist.',
  },
  bn: {
    network: 'ecomsbd নেটওয়ার্ক',
    deals: 'ডিল',
    earn: 'ক্রিয়েটর হিসেবে আয় করুন',
    forSellers: 'সেলারদের জন্য',
    dealsTitle: 'বাংলাদেশি সেলারদের ডিল',
    dealsSub: 'পছন্দের পণ্য প্রচার করুন, প্রতিটি ডেলিভারি হওয়া অর্ডারে আয় করুন।',
    search: 'খুঁজুন',
    searchPlaceholder: 'পাঞ্জাবি, শাড়ি, ইয়ারবাড…',
    all: 'সব',
    sortRecommended: 'সুপারিশকৃত',
    sortNew: 'নতুন',
    sortCommission: 'সর্বোচ্চ কমিশন',
    perDelivered: '/ ডেলিভারি হওয়া অর্ডার',
    creatorsEarning: '{band} জন ক্রিয়েটর আয় করছেন',
    takeDeal: 'ডিল নিন',
    loadMore: 'আরও দেখুন',
    empty: 'এখনো কোনো ডিল মেলেনি। অন্য ক্যাটাগরি দেখুন।',
    gone: 'এই ডিল এখন নেই।',
    creatorGone: 'এই ক্রিয়েটর পেজটি এখন নেই',
    shopGone: 'এই শপ পেজটি এখন নেই',
    testShop: 'টেস্ট শপ। শুধু এই লিংক যাদের কাছে আছে, তারা এক ঘণ্টা এই পেজ দেখতে পান। এখানে কিছু বিক্রি হয় না।',
    unavailable: 'এই মুহূর্তে ডিল দেখা যাচ্ছে না। একটু পরে আবার চেষ্টা করুন।',
    by: '{seller}',
    price: 'দাম',
    terms: 'সহজ ভাষায় শর্ত',
    termPercent: 'পণ্যের দামের {rate} আপনার আয়।',
    termFixed: 'প্রতিটি পণ্যে {amount} আপনার আয়।',
    termDelivered: 'শুধু ডেলিভারি হওয়া অর্ডারে আয়; রিটার্ন বা বাতিলে নয়।',
    termWindow: 'আপনার লিংকে ক্লিকের {days} দিনের মধ্যে অর্ডার এলে গণ্য হবে।',
    termDiscount: 'আপনার কোডে ফলোয়াররা {rate} ছাড় পাবেন।',
    termSamples: 'ফ্রি স্যাম্পল চাওয়া যাবে।',
    termLevel: 'লেভেল {level} থেকে ক্রিয়েটররা নিতে পারবেন।',
    simulator: 'কত আয় হতে পারে',
    simulatorRow: '{delivered}টা ডেলিভারি = {earn}',
    kitLocked: 'ডিল নিলে ক্যাপশন, হুক আর ভিডিও স্ক্রিপ্ট খুলে যাবে।',
    similar: 'একই রকম ডিল',
    level: 'লেভেল {level}',
    storefrontEmpty: 'এখানে এখনো কোনো পণ্য নেই।',
    meet: '{name}-এর পরিচয়',
    order: 'অর্ডার করুন',
    useCode: 'অর্ডারের সময় বিক্রেতাকে এই কোডটি বলুন: {code}',
    orderTitle: 'পণ্যটি অর্ডার করুন',
    orderName: 'আপনার নাম',
    orderPhone: 'মোবাইল নম্বর',
    orderAddress: 'পূর্ণ ঠিকানা',
    orderDistrict: 'জেলা',
    orderQty: 'পরিমাণ',
    orderQtyWrong: '{min} থেকে {max}-এর মধ্যে একটি পূর্ণ সংখ্যা লিখুন।',
    orderSummary: '{qty} × {price} = {total}, ডেলিভারি চার্জ ছাড়া। বিক্রেতা মোট টাকা নিশ্চিত করবেন।',
    orderNote: 'নোট (ঐচ্ছিক)',
    orderSend: 'অর্ডার করুন (ক্যাশ অন ডেলিভারি)',
    orderDone: 'ধন্যবাদ! অর্ডার নিশ্চিত করতে বিক্রেতা আপনাকে কল করবেন।',
    orderPreview: 'ক্রেতা প্রিভিউ। আপনার ক্রেতা এই পেজটিই পাবেন। ফর্মটি কিছু পাঠায় না, কোনো অর্ডারও হয় না।',
    orderPreviewDone: 'ফর্ম ঠিক আছে। এটি প্রিভিউ: কিছু পাঠানো হয়নি, কোনো অর্ডারও হয়নি।',
    orderFailed: 'অর্ডার পাঠানো যায়নি। তথ্যগুলো দেখে আবার চেষ্টা করুন।',
    sellerDeals: 'এই সেলারের ডিল',
    language: 'English',
    notFound: 'এই পেজটি নেই।',
  },
};
