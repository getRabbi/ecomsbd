import type { HireTerms, RatePackage } from './channel';

/**
 * V6 Creator Hire in the workstation, Phase H1 (spec §3.1): the creator's
 * channels and connections, portfolio, rate card, media kit and hire settings.
 * Types mirror `/v1/social/*`, `/v1/rate-card`, `/v1/portfolio`, `/v1/media-kit`.
 */

export interface SocialChannelView {
  id: string;
  platform: string;
  url: string;
  handle: string | null;
  title: string | null;
  followers: number | null;
  /** `T2`: read through TikTok's Sandbox, for testing only. */
  verified_level: 'L0' | 'L1' | 'L2' | 'T2';
  status: 'PENDING' | 'VERIFIED';
  ownership_code: string | null;
  ownership_how_to: { en: string; bn: string } | null;
}

export interface PlatformStatus {
  code: string;
  name: string;
  verified_views: boolean;
  needs_connection: boolean;
  available: boolean;
  blocked: string | null;
}

export interface SocialConnectionView {
  id: string;
  platform: string;
  account_name: string | null;
  status: 'LIVE' | 'EXPIRED';
}

export interface PortfolioItemView {
  id: string;
  platform: string;
  url: string;
  title: string | null;
  views: number | null;
  source_level: 'L0' | 'L1' | 'L2' | 'T2';
  /** TikTok's picture link while it still works. */
  cover_url?: string | null;
  available: boolean;
  hidden: boolean;
  featured: boolean;
}

export interface HireSettingsView {
  max_active_hires: number;
  availability_status: 'OPEN' | 'BUSY' | 'CLOSED';
  available_from: string | null;
  adult_attested_at: string | null;
}

export interface RateCardView {
  published: boolean;
  note_en: string | null;
  note_bn: string | null;
  version: number;
  packages: RatePackage[];
}

export interface MediaKitForm {
  published: boolean;
  headline_en: string | null;
  headline_bn: string | null;
  brands: string[];
  show_brands: boolean;
  style_tags: string[];
}

export interface HireFormat {
  code: string;
  platforms: string[];
  pricing: string[];
  cpm_platforms: string[];
  sla_days: number;
  licensed: boolean;
}

/** Amount fields each pricing model asks for, in form order (spec §2.3). */
export const TERM_FIELDS: Record<string, string[]> = {
  FLAT: ['price_paisa'],
  CPM: ['rate_per_1000_paisa', 'cap_paisa'],
  FLAT_PLUS_CPM: ['base_paisa', 'rate_per_1000_paisa', 'cap_paisa'],
  CPC: ['rate_per_click_paisa', 'cap_paisa'],
};
export const LICENCES = ['ORGANIC_90D', 'PAID_ADS_90D', 'PAID_ADS_1Y', 'PERPETUAL'] as const;

/** Models a creator can price on a package here (CPA and hybrids are agreed in a hire). */
export function packageModels(format: HireFormat, platform: string | null): string[] {
  return format.pricing.filter((model) => {
    if (!(model in TERM_FIELDS)) return false;
    return !model.includes('CPM') || (platform !== null && format.cpm_platforms.includes(platform));
  });
}

/** Taka text ("1500" or "1500.50") to paisa; `null` when it is not an amount. */
export function takaToPaisa(text: string): number | null {
  const clean = text.trim().replace(/,/g, '').replace(/[০-৯]/g, (d) => String('০১২৩৪৫৬৭৮৯'.indexOf(d)));
  const match = /^(\d{1,9})(?:\.(\d{1,2}))?$/.exec(clean);
  return match ? Number(match[1]) * 100 + Number((match[2] ?? '').padEnd(2, '0')) : null;
}

export function paisaToTaka(value: unknown): string {
  if (typeof value !== 'number') return '';
  return value % 100 ? (value / 100).toFixed(2) : String(value / 100);
}

/** Terms from the form's taka fields; `null` while an amount is missing or zero. */
export function buildTerms(model: string, amounts: Record<string, string>, licence: string | null): HireTerms | null {
  const terms: HireTerms = { model };
  for (const key of TERM_FIELDS[model] ?? []) {
    const paisa = takaToPaisa(amounts[key] ?? '');
    if (!paisa) return null;
    terms[key] = paisa;
  }
  if (model === 'FLAT_PLUS_CPM' && Number(terms.cap_paisa) < Number(terms.base_paisa)) return null;
  if (licence) terms.licence = licence;
  return terms;
}

export function splitList(text: string): string[] {
  return [...new Set(text.split(/[,\n]/).map((item) => item.trim()).filter(Boolean))];
}

export const hireEn = {
  'nav.studioHire': 'Paid work',
  'nav.studioChannels': 'Channels',
  'nav.studioRateCard': 'Rate card',
  'hire.ch.title': 'Channels and videos',
  'hire.ch.subtitle': 'Prove your channels so sellers see verified numbers.',
  'hire.ch.add': 'Add a YouTube channel',
  'hire.ch.link': 'Channel or video link',
  'hire.ch.addButton': 'Add',
  'hire.ch.code': 'Your code',
  'hire.ch.verify': 'Verify',
  'hire.ch.videoLink': 'Video link (if the code is in a video description)',
  'hire.ch.remove': 'Remove',
  'hire.ch.verified': 'Verified',
  'hire.ch.pending': 'Waiting for the code',
  'hire.ch.empty': 'No channel yet. Add your first one.',
  'hire.ch.connect': 'Connect {name}',
  'hire.ch.connections': 'Connected accounts',
  'hire.ch.linkOff': 'Adding YouTube links is not open yet. You can still take deals and work without it.',
  'hire.ch.notYet': '{name} is waiting for the platform’s approval. You can still work with flat prices there.',
  'hire.ch.expired': 'Expired: connect again',
  'hire.ch.disconnect': 'Disconnect',
  'hire.ch.followers': 'followers',
  'hire.ch.result.connected': 'Connected. Your verified numbers will show on your profile.',
  'hire.ch.result.declined': 'You did not allow the connection. Nothing changed.',
  'hire.ch.result.expired': 'That link is no longer valid. Start again.',
  'hire.ch.result.failed': 'The connection did not work. Try again later.',
  'hire.pf.title': 'Portfolio',
  'hire.pf.sub': 'Your latest YouTube videos sync every night: hide what you do not want on your public page. TikTok videos are here only if you chose them.',
  'hire.pf.addLink': 'Add one of your videos by link',
  'hire.pf.hide': 'Hide',
  'hire.pf.show': 'Show',
  'hire.pf.feature': 'Feature',
  'hire.pf.unfeature': 'Stop featuring',
  'hire.pf.empty': 'No videos yet. YouTube videos appear after the first nightly sync.',
  'hire.pf.gone': 'No longer public',
  'hire.pf.views': 'verified views',
  'hire.rc.title': 'Rate card',
  'hire.rc.subtitle': 'What sellers pay for your work. They can hire you straight from a package.',
  'hire.rc.add': 'Add a package',
  'hire.rc.save': 'Save rate card',
  'hire.rc.saved': 'Saved. Your public page updates in a moment.',
  'hire.rc.publish': 'Show on my public page',
  'hire.rc.format': 'What you deliver',
  'hire.rc.platform': 'Platform',
  'hire.rc.name': 'Name (optional)',
  'hire.rc.model': 'Price model',
  'hire.rc.days': 'Delivery (days)',
  'hire.rc.revisions': 'Revisions',
  'hire.rc.remove': 'Remove package',
  'hire.rc.licence': 'Licence',
  'hire.rc.invalid': 'Fill every amount. A cap cannot be below the base price.',
  'hire.rc.note': 'Note for sellers (English)',
  'hire.rc.noteBn': 'Note for sellers (Bangla)',
  'hire.model.FLAT': 'Fixed price',
  'hire.model.CPM': 'Per 1,000 verified views',
  'hire.model.FLAT_PLUS_CPM': 'Fixed price + views',
  'hire.model.CPC': 'Per click',
  'hire.model.CPA': 'Commission on delivered orders',
  'hire.model.HYBRID': 'Fixed or views + commission',
  'hire.term.price_paisa': 'Price (৳)',
  'hire.term.base_paisa': 'Base price (৳)',
  'hire.term.rate_per_1000_paisa': 'Per 1,000 views (৳)',
  'hire.term.rate_per_click_paisa': 'Per click (৳)',
  'hire.term.cap_paisa': 'At most (৳)',
  'hire.licence.ORGANIC_90D': 'Organic posts, 90 days',
  'hire.licence.PAID_ADS_90D': 'Paid ads, 90 days',
  'hire.licence.PAID_ADS_1Y': 'Paid ads, 1 year',
  'hire.licence.PERPETUAL': 'Forever',
  'hire.set.title': 'Availability',
  'hire.set.max': 'Jobs at the same time',
  'hire.set.status': 'Taking work?',
  'hire.set.OPEN': 'Yes, open for work',
  'hire.set.BUSY': 'Busy until a date',
  'hire.set.CLOSED': 'No, not now',
  'hire.set.until': 'Busy until',
  'hire.set.adult': 'I confirm that I am 18 or older. Paid hires need this.',
  'hire.set.adultDone': 'You confirmed you are 18 or older.',
  'hire.set.save': 'Save',
  'hire.mk.title': 'About and media kit',
  'hire.mk.publish': 'Publish my media kit page',
  'hire.mk.headline': 'One line about you (English)',
  'hire.mk.headlineBn': 'One line about you (Bangla)',
  'hire.mk.brands': 'Brands you worked with (comma between)',
  'hire.mk.showBrands': 'Show these brands publicly',
  'hire.mk.styles': 'Style and equipment (comma between)',
  'hire.mk.save': 'Save media kit',
};

export const hireBn: typeof hireEn = {
  'nav.studioHire': 'পেইড কাজ',
  'nav.studioChannels': 'চ্যানেল',
  'nav.studioRateCard': 'রেট কার্ড',
  'hire.ch.title': 'চ্যানেল ও ভিডিও',
  'hire.ch.subtitle': 'চ্যানেল যাচাই করুন, তাহলে সেলাররা যাচাই করা সংখ্যা দেখবেন।',
  'hire.ch.add': 'ইউটিউব চ্যানেল যোগ করুন',
  'hire.ch.link': 'চ্যানেল বা ভিডিওর লিংক',
  'hire.ch.addButton': 'যোগ করুন',
  'hire.ch.code': 'আপনার কোড',
  'hire.ch.verify': 'যাচাই করুন',
  'hire.ch.videoLink': 'ভিডিওর লিংক (কোডটি ভিডিওর বিবরণে থাকলে)',
  'hire.ch.remove': 'সরান',
  'hire.ch.verified': 'যাচাই করা',
  'hire.ch.pending': 'কোডের অপেক্ষায়',
  'hire.ch.empty': 'এখনো কোনো চ্যানেল নেই। প্রথমটি যোগ করুন।',
  'hire.ch.connect': '{name} কানেক্ট করুন',
  'hire.ch.connections': 'কানেক্ট করা অ্যাকাউন্ট',
  'hire.ch.linkOff': 'YouTube লিংক যোগ করা এখনো চালু হয়নি। এটি ছাড়াই ডিল নিতে ও কাজ করতে পারবেন।',
  'hire.ch.notYet': '{name} প্ল্যাটফর্মের অনুমোদনের অপেক্ষায়। ততদিন সেখানে নির্দিষ্ট দামে কাজ করতে পারবেন।',
  'hire.ch.expired': 'মেয়াদ শেষ: আবার কানেক্ট করুন',
  'hire.ch.disconnect': 'ডিসকানেক্ট করুন',
  'hire.ch.followers': 'ফলোয়ার',
  'hire.ch.result.connected': 'কানেক্ট হয়েছে। যাচাই করা সংখ্যা আপনার প্রোফাইলে দেখা যাবে।',
  'hire.ch.result.declined': 'আপনি অনুমতি দেননি। কিছু বদলায়নি।',
  'hire.ch.result.expired': 'লিংকটির মেয়াদ শেষ। আবার শুরু করুন।',
  'hire.ch.result.failed': 'কানেক্ট হয়নি। একটু পরে আবার চেষ্টা করুন।',
  'hire.pf.title': 'পোর্টফোলিও',
  'hire.pf.sub': 'নতুন YouTube ভিডিও প্রতি রাতে নিজে থেকে আসে: পাবলিক পেজে যা দেখাতে চান না, লুকিয়ে রাখুন। TikTok ভিডিও শুধু আপনি বেছে নিলেই এখানে আসে।',
  'hire.pf.addLink': 'লিংক দিয়ে নিজের ভিডিও যোগ করুন',
  'hire.pf.hide': 'লুকান',
  'hire.pf.show': 'দেখান',
  'hire.pf.feature': 'সামনে রাখুন',
  'hire.pf.unfeature': 'সামনে থেকে সরান',
  'hire.pf.empty': 'এখনো কোনো ভিডিও নেই। প্রথম রাতের সিঙ্কের পরে YouTube ভিডিও আসবে।',
  'hire.pf.gone': 'এখন আর পাবলিক নয়',
  'hire.pf.views': 'যাচাই করা ভিউ',
  'hire.rc.title': 'রেট কার্ড',
  'hire.rc.subtitle': 'আপনার কাজের দাম। সেলাররা সরাসরি প্যাকেজ থেকে হায়ার করতে পারবেন।',
  'hire.rc.add': 'প্যাকেজ যোগ করুন',
  'hire.rc.save': 'রেট কার্ড সেভ করুন',
  'hire.rc.saved': 'সেভ হয়েছে। একটু পরেই পাবলিক পেজ আপডেট হবে।',
  'hire.rc.publish': 'আমার পাবলিক পেজে দেখান',
  'hire.rc.format': 'কী দেবেন',
  'hire.rc.platform': 'প্ল্যাটফর্ম',
  'hire.rc.name': 'নাম (ঐচ্ছিক)',
  'hire.rc.model': 'দামের ধরন',
  'hire.rc.days': 'ডেলিভারি (দিন)',
  'hire.rc.revisions': 'সংশোধন',
  'hire.rc.remove': 'প্যাকেজ সরান',
  'hire.rc.licence': 'লাইসেন্স',
  'hire.rc.invalid': 'সব দাম লিখুন। সর্বোচ্চ দাম মূল দামের চেয়ে কম হতে পারে না।',
  'hire.rc.note': 'সেলারদের জন্য কথা (ইংরেজি)',
  'hire.rc.noteBn': 'সেলারদের জন্য কথা (বাংলা)',
  'hire.model.FLAT': 'নির্দিষ্ট দাম',
  'hire.model.CPM': 'প্রতি ১,০০০ যাচাই করা ভিউ',
  'hire.model.FLAT_PLUS_CPM': 'নির্দিষ্ট দাম + ভিউ',
  'hire.model.CPC': 'প্রতি ক্লিক',
  'hire.model.CPA': 'ডেলিভারি হওয়া অর্ডারে কমিশন',
  'hire.model.HYBRID': 'নির্দিষ্ট বা ভিউ + কমিশন',
  'hire.term.price_paisa': 'দাম (৳)',
  'hire.term.base_paisa': 'মূল দাম (৳)',
  'hire.term.rate_per_1000_paisa': 'প্রতি ১,০০০ ভিউ (৳)',
  'hire.term.rate_per_click_paisa': 'প্রতি ক্লিক (৳)',
  'hire.term.cap_paisa': 'সর্বোচ্চ (৳)',
  'hire.licence.ORGANIC_90D': 'সাধারণ পোস্ট, ৯০ দিন',
  'hire.licence.PAID_ADS_90D': 'পেইড বিজ্ঞাপন, ৯০ দিন',
  'hire.licence.PAID_ADS_1Y': 'পেইড বিজ্ঞাপন, ১ বছর',
  'hire.licence.PERPETUAL': 'চিরদিনের জন্য',
  'hire.set.title': 'কাজ নেওয়া',
  'hire.set.max': 'একসাথে কয়টি কাজ',
  'hire.set.status': 'এখন কাজ নিচ্ছেন?',
  'hire.set.OPEN': 'হ্যাঁ, নিচ্ছি',
  'hire.set.BUSY': 'একটি তারিখ পর্যন্ত ব্যস্ত',
  'hire.set.CLOSED': 'না, এখন নয়',
  'hire.set.until': 'যে তারিখ পর্যন্ত ব্যস্ত',
  'hire.set.adult': 'আমার বয়স ১৮ বা তার বেশি। পেইড কাজের জন্য এটি দরকার।',
  'hire.set.adultDone': 'আপনি জানিয়েছেন আপনার বয়স ১৮ বা তার বেশি।',
  'hire.set.save': 'সেভ করুন',
  'hire.mk.title': 'পরিচিতি ও মিডিয়া কিট',
  'hire.mk.publish': 'মিডিয়া কিট পেজ প্রকাশ করুন',
  'hire.mk.headline': 'নিজের সম্পর্কে এক লাইন (ইংরেজি)',
  'hire.mk.headlineBn': 'নিজের সম্পর্কে এক লাইন (বাংলা)',
  'hire.mk.brands': 'যেসব ব্র্যান্ডের সাথে কাজ করেছেন (কমা দিন)',
  'hire.mk.showBrands': 'ব্র্যান্ডগুলো সবাইকে দেখান',
  'hire.mk.styles': 'স্টাইল ও সরঞ্জাম (কমা দিন)',
  'hire.mk.save': 'মিডিয়া কিট সেভ করুন',
};
