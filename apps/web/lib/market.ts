/**
 * V5 Creator Marketplace in the workstation (WP-M0.5).
 *
 * A shop with `market_enabled` gets a "Creators" section (`/creators/*`); a
 * creator workspace gets the Studio (`/studio/*`). Both are placeholders until
 * their phases ship. The public network lives on ecomsbd.com under the route
 * names below, so none of them may ever be a workspace route: the apex
 * redirects every `(app)` folder name to app.ecomsbd.com (`next.config.ts`).
 */

/** Top-level public route folders the network will use (spec §1.4, §2.5). */
export const MARKET_PUBLIC_ROUTES = ['deals', 'u', 'shop', 'o', 'go', 'earn', 'bn'] as const;

/** Studio sections (spec §5.3), in nav order; `''` is the feed at `/studio`. */
export const STUDIO_SECTIONS = ['', 'deals', 'earnings', 'inbox', 'level', 'profile'] as const;
export type StudioSection = (typeof STUDIO_SECTIONS)[number];

/** The Studio section a `/studio/...` path is in; an unknown one is the feed. */
export function studioSection(segments: string[] | undefined): StudioSection {
  const first = segments?.[0] ?? '';
  return (STUDIO_SECTIONS as readonly string[]).includes(first) ? (first as StudioSection) : '';
}

export const marketEn = {
  'nav.creators': 'Creators',
  'nav.studio': 'Studio',
  'nav.studioFeed': 'Feed',
  'nav.studioDeals': 'My deals',
  'nav.studioEarnings': 'Earnings',
  'nav.studioInbox': 'Inbox',
  'nav.studioProfile': 'Profile',
  'mkt.creatorsSubtitle': 'Creators promote your products and earn only on delivered orders.',
  'mkt.soonTitle': 'Coming soon',
  'mkt.studioTitle': 'Creator Studio',
  'mkt.studioSubtitle': 'Take deals, share your link and earn on every delivered order.',
  'mkt.join.title': 'Join ecomsbd Network',
  'mkt.join.body': 'Creators promote your products; you pay commission only on delivered orders. Read and accept the marketplace terms to publish deals.',
  'mkt.join.accept': 'Accept the terms and join',
  'mkt.join.done': 'You are part of ecomsbd Network.',
  'mkt.join.ownerOnly': 'Only the shop owner can accept the marketplace terms.',
  'mkt.overview.deals': 'Your deals',
  'mkt.overview.newDeal': 'Create a deal',
  'mkt.overview.settings': 'Network settings',
  'mkt.deals.title': 'Deals for creators',
  'mkt.deals.empty': 'Create your first deal — it takes 2 minutes.',
  'mkt.deals.perDelivered': '{amount} / delivered order',
  'mkt.status.DRAFT': 'Draft',
  'mkt.status.PENDING_REVIEW': 'In review',
  'mkt.status.ACTIVE': 'Live',
  'mkt.status.PAUSED': 'Paused',
  'mkt.status.ENDED': 'Ended',
  'mkt.status.REJECTED': 'Rejected',
  'mkt.action.pause': 'Pause',
  'mkt.action.resume': 'Resume',
  'mkt.action.end': 'End',
  'mkt.action.edit': 'Edit',
  'mkt.wizard.title': 'New deal',
  'mkt.wizard.step1': '1. Product',
  'mkt.wizard.step2': '2. Commission',
  'mkt.wizard.step3': '3. Words',
  'mkt.wizard.step4': '4. Publish',
  'mkt.wizard.product': 'Product',
  'mkt.wizard.searchProduct': 'Search your products',
  'mkt.wizard.category': 'Category',
  'mkt.wizard.create': 'Continue',
  'mkt.wizard.rate': 'Commission (%)',
  'mkt.wizard.suggested': 'Suggested {low}–{high}%, best {best}%',
  'mkt.wizard.profit': 'Your profit per delivered order: {amount}',
  'mkt.wizard.breakEven': 'No loss even if only {rate} of parcels are delivered',
  'mkt.wizard.noBreakEven': 'At this rate a delivered order makes no profit.',
  'mkt.wizard.estimate': 'Estimate: based on typical BD delivery numbers until your shop has more history.',
  'mkt.wizard.creatorEarns': 'A creator earns {amount} per delivered order',
  'mkt.wizard.saveTerms': 'Save commission',
  'mkt.wizard.copilot': 'Write it with AI',
  'mkt.wizard.copilotOff': 'AI writing is not available right now; write the words yourself.',
  'mkt.wizard.titleEn': 'Title (English)',
  'mkt.wizard.titleBn': 'Title (Bangla)',
  'mkt.wizard.descEn': 'Description (English)',
  'mkt.wizard.descBn': 'Description (Bangla)',
  'mkt.wizard.tags': 'Tags (comma separated)',
  'mkt.wizard.saveWords': 'Save words',
  'mkt.wizard.publish': 'Publish deal',
  'mkt.wizard.published': 'Your deal is live on ecomsbd Network.',
  'mkt.wizard.held': 'Your deal is waiting for review. We will tell you when it is live.',
  'mkt.wizard.kit': 'Content kit preview',
  'mkt.settings.title': 'Network settings',
  'mkt.settings.publicPage': 'Public seller page',
  'mkt.settings.publicSlug': 'Page address (ecomsbd.com/shop/…)',
  'mkt.settings.publicName': 'Name shown on deals',
  'mkt.settings.enabled': 'Show my public page',
  'mkt.settings.save': 'Save',
  'mkt.saved': 'Saved.',
  'mkt.studio.createTitle': 'Become a creator',
  'mkt.studio.createBody': 'Create your creator workspace to take deals and earn on delivered orders. Your shop stays as it is.',
  'mkt.studio.createName': 'Your creator name',
  'mkt.studio.create': 'Create creator workspace',
  'mkt.studio.closed': 'Creator sign-up opens soon.',
  'mkt.studio.switch': 'Open my creator workspace',
  'mkt.onb.title': 'Set up your creator profile',
  'mkt.onb.handle': 'Choose your handle',
  'mkt.profile.private': 'This is a test profile. It has no public page, so its link cannot be shared.',
  'mkt.onb.handleHint': '3–24 letters, numbers, _ or . — your page will be ecomsbd.com/@handle',
  'mkt.onb.niches': 'Pick at least 3 niches',
  'mkt.onb.channel': 'Add a channel you post on',
  'mkt.onb.platform': 'Platform',
  'mkt.onb.url': 'Link',
  'mkt.onb.followers': 'Followers (your own count; support verifies it later)',
  'mkt.onb.districts': 'Where is your audience?',
  'mkt.onb.terms': 'Accept the creator terms: commission is earned only on delivered orders, released after a short hold for returns.',
  'mkt.onb.accept': 'Accept and finish',
  'mkt.onb.next': 'Next',
  'mkt.onb.done': 'Your profile is ready. Deals for you will appear here.',
  'mkt.profile.title': 'Profile',
  'mkt.profile.handle': 'Handle',
  'mkt.profile.handleHint': '3–24 letters, numbers, _ or . — you can change it once in 30 days. Your old page address keeps working for 90 days.',
  'mkt.profile.niches': 'Niches (3 to 8)',
  'mkt.profile.bioEn': 'Bio (English)',
  'mkt.profile.bioBn': 'Bio (Bangla)',
  'mkt.profile.photo': 'Profile photo',
  'mkt.profile.photoAdd': 'Upload photo',
  'mkt.profile.photoChange': 'Change photo',
  'mkt.profile.photoHint': 'Shops see it on your card and public page. JPEG, PNG or WebP.',
  'mkt.photoBad': 'This photo cannot be used. Take a JPG, PNG or WebP photo.',
  'mkt.profile.channels': 'Channels',
  'mkt.profile.verified': 'verified',
  'mkt.profile.declared': 'declared',
  'mkt.profile.remove': 'Remove',
  'mkt.profile.add': 'Add channel',
};

export type MarketKey = keyof typeof marketEn;

export const marketBn: Record<MarketKey, string> = {
  'nav.creators': 'ক্রিয়েটর',
  'nav.studio': 'স্টুডিও',
  'nav.studioFeed': 'ফিড',
  'nav.studioDeals': 'আমার ডিল',
  'nav.studioEarnings': 'আয়',
  'nav.studioInbox': 'ইনবক্স',
  'nav.studioProfile': 'প্রোফাইল',
  'mkt.creatorsSubtitle': 'ক্রিয়েটররা আপনার পণ্য প্রচার করেন, আর কমিশন পান শুধু ডেলিভারি হওয়া অর্ডারে।',
  'mkt.soonTitle': 'শিগগিরই আসছে',
  'mkt.studioTitle': 'ক্রিয়েটর স্টুডিও',
  'mkt.studioSubtitle': 'ডিল নিন, লিংক শেয়ার করুন, প্রতিটি ডেলিভারি হওয়া অর্ডারে আয় করুন।',
  'mkt.join.title': 'ecomsbd Network-এ যোগ দিন',
  'mkt.join.body': 'ক্রিয়েটররা আপনার পণ্য প্রচার করবেন; কমিশন দেবেন শুধু ডেলিভারি হওয়া অর্ডারে। ডিল প্রকাশ করতে মার্কেটপ্লেসের শর্ত পড়ে মেনে নিন।',
  'mkt.join.accept': 'শর্ত মেনে যোগ দিন',
  'mkt.join.done': 'আপনি ecomsbd Network-এর অংশ।',
  'mkt.join.ownerOnly': 'শুধু শপের মালিক মার্কেটপ্লেসের শর্ত মেনে নিতে পারেন।',
  'mkt.overview.deals': 'আপনার ডিল',
  'mkt.overview.newDeal': 'নতুন ডিল তৈরি করুন',
  'mkt.overview.settings': 'নেটওয়ার্ক সেটিংস',
  'mkt.deals.title': 'ক্রিয়েটরদের জন্য ডিল',
  'mkt.deals.empty': 'প্রথম ডিল তৈরি করুন — ২ মিনিট লাগবে।',
  'mkt.deals.perDelivered': '{amount} / ডেলিভারি হওয়া অর্ডার',
  'mkt.status.DRAFT': 'খসড়া',
  'mkt.status.PENDING_REVIEW': 'রিভিউতে',
  'mkt.status.ACTIVE': 'চালু',
  'mkt.status.PAUSED': 'থামানো',
  'mkt.status.ENDED': 'শেষ',
  'mkt.status.REJECTED': 'বাতিল',
  'mkt.action.pause': 'থামান',
  'mkt.action.resume': 'আবার চালু করুন',
  'mkt.action.end': 'শেষ করুন',
  'mkt.action.edit': 'এডিট',
  'mkt.wizard.title': 'নতুন ডিল',
  'mkt.wizard.step1': '১. পণ্য',
  'mkt.wizard.step2': '২. কমিশন',
  'mkt.wizard.step3': '৩. লেখা',
  'mkt.wizard.step4': '৪. প্রকাশ',
  'mkt.wizard.product': 'পণ্য',
  'mkt.wizard.searchProduct': 'আপনার পণ্য খুঁজুন',
  'mkt.wizard.category': 'ক্যাটাগরি',
  'mkt.wizard.create': 'এগিয়ে যান',
  'mkt.wizard.rate': 'কমিশন (%)',
  'mkt.wizard.suggested': 'সুপারিশ {low}–{high}%, সেরা {best}%',
  'mkt.wizard.profit': 'প্রতি ডেলিভারিতে আপনার লাভ: {amount}',
  'mkt.wizard.breakEven': '{rate} পার্সেল ডেলিভারি হলেও লস নেই',
  'mkt.wizard.noBreakEven': 'এই রেটে ডেলিভারি হওয়া অর্ডারে লাভ থাকে না।',
  'mkt.wizard.estimate': 'আনুমানিক: আপনার শপের যথেষ্ট ইতিহাস না হওয়া পর্যন্ত সাধারণ ডেলিভারির হিসাব ধরা হয়েছে।',
  'mkt.wizard.creatorEarns': 'ক্রিয়েটর প্রতি ডেলিভারিতে পাবেন {amount}',
  'mkt.wizard.saveTerms': 'কমিশন সেভ করুন',
  'mkt.wizard.copilot': 'AI দিয়ে লিখুন',
  'mkt.wizard.copilotOff': 'এই মুহূর্তে AI লেখা পাওয়া যাচ্ছে না; নিজে লিখুন।',
  'mkt.wizard.titleEn': 'শিরোনাম (ইংরেজি)',
  'mkt.wizard.titleBn': 'শিরোনাম (বাংলা)',
  'mkt.wizard.descEn': 'বিবরণ (ইংরেজি)',
  'mkt.wizard.descBn': 'বিবরণ (বাংলা)',
  'mkt.wizard.tags': 'ট্যাগ (কমা দিয়ে আলাদা)',
  'mkt.wizard.saveWords': 'লেখা সেভ করুন',
  'mkt.wizard.publish': 'ডিল প্রকাশ করুন',
  'mkt.wizard.published': 'আপনার ডিল ecomsbd Network-এ চালু হয়েছে।',
  'mkt.wizard.held': 'আপনার ডিল রিভিউয়ের অপেক্ষায়। চালু হলে জানিয়ে দেব।',
  'mkt.wizard.kit': 'কনটেন্ট কিটের প্রিভিউ',
  'mkt.settings.title': 'নেটওয়ার্ক সেটিংস',
  'mkt.settings.publicPage': 'পাবলিক সেলার পেজ',
  'mkt.settings.publicSlug': 'পেজের ঠিকানা (ecomsbd.com/shop/…)',
  'mkt.settings.publicName': 'ডিলে যে নাম দেখাবে',
  'mkt.settings.enabled': 'আমার পাবলিক পেজ দেখান',
  'mkt.settings.save': 'সেভ করুন',
  'mkt.saved': 'সেভ হয়েছে।',
  'mkt.studio.createTitle': 'ক্রিয়েটর হোন',
  'mkt.studio.createBody': 'ডিল নিতে আর ডেলিভারি হওয়া অর্ডারে আয় করতে ক্রিয়েটর ওয়ার্কস্পেস তৈরি করুন। আপনার শপ যেমন আছে তেমনই থাকবে।',
  'mkt.studio.createName': 'আপনার ক্রিয়েটর নাম',
  'mkt.studio.create': 'ক্রিয়েটর ওয়ার্কস্পেস তৈরি করুন',
  'mkt.studio.closed': 'ক্রিয়েটর সাইন-আপ শিগগিরই চালু হবে।',
  'mkt.studio.switch': 'আমার ক্রিয়েটর ওয়ার্কস্পেস খুলুন',
  'mkt.onb.title': 'ক্রিয়েটর প্রোফাইল সাজান',
  'mkt.onb.handle': 'আপনার হ্যান্ডেল বেছে নিন',
  'mkt.profile.private': 'এটি একটি টেস্ট প্রোফাইল। এর কোনো পাবলিক পেজ নেই, তাই লিংক শেয়ার করা যাবে না।',
  'mkt.onb.handleHint': '৩–২৪টি অক্ষর, সংখ্যা, _ বা . — আপনার পেজ হবে ecomsbd.com/@handle',
  'mkt.onb.niches': 'কমপক্ষে ৩টি বিষয় বেছে নিন',
  'mkt.onb.channel': 'যেখানে পোস্ট করেন সেই চ্যানেল যোগ করুন',
  'mkt.onb.platform': 'প্ল্যাটফর্ম',
  'mkt.onb.url': 'লিংক',
  'mkt.onb.followers': 'ফলোয়ার (আপনার দেওয়া সংখ্যা; পরে সাপোর্ট যাচাই করবে)',
  'mkt.onb.districts': 'আপনার অডিয়েন্স কোথায়?',
  'mkt.onb.terms': 'ক্রিয়েটরের শর্ত মেনে নিন: কমিশন শুধু ডেলিভারি হওয়া অর্ডারে, রিটার্নের জন্য অল্প কিছুদিন রাখার পর ছাড়া হয়।',
  'mkt.onb.accept': 'মেনে নিয়ে শেষ করুন',
  'mkt.onb.next': 'পরের ধাপ',
  'mkt.onb.done': 'আপনার প্রোফাইল তৈরি। আপনার জন্য ডিল এখানে আসবে।',
  'mkt.profile.title': 'প্রোফাইল',
  'mkt.profile.handle': 'হ্যান্ডেল',
  'mkt.profile.handleHint': '৩–২৪টি অক্ষর, সংখ্যা, _ বা . — ৩০ দিনে একবার বদলানো যায়। আপনার পুরোনো পেজের ঠিকানা ৯০ দিন কাজ করবে।',
  'mkt.profile.niches': 'বিষয় (৩ থেকে ৮টি)',
  'mkt.profile.bioEn': 'বায়ো (ইংরেজি)',
  'mkt.profile.bioBn': 'বায়ো (বাংলা)',
  'mkt.profile.photo': 'প্রোফাইল ছবি',
  'mkt.profile.photoAdd': 'ছবি দিন',
  'mkt.profile.photoChange': 'ছবি বদলান',
  'mkt.profile.photoHint': 'শপরা আপনার কার্ড আর পাবলিক পেজে এটা দেখে। JPEG, PNG বা WebP।',
  'mkt.photoBad': 'এই ছবি নেওয়া যাচ্ছে না। JPG, PNG বা WebP ছবি দিন।',
  'mkt.profile.channels': 'চ্যানেল',
  'mkt.profile.verified': 'যাচাই করা',
  'mkt.profile.declared': 'নিজের দেওয়া',
  'mkt.profile.remove': 'সরান',
  'mkt.profile.add': 'চ্যানেল যোগ করুন',
};

// ------------------------------------------------------- workspace types ---

export interface Terms {
  basis?: 'PERCENT' | 'FIXED';
  rate_bps?: number | null;
  fixed_paisa_per_unit?: number | null;
  [key: string]: unknown;
}

export interface ListingView {
  id: string;
  slug: string;
  product_id: string;
  title_en: string;
  title_bn: string | null;
  description_en: string | null;
  description_bn: string | null;
  category: string;
  tags: string[];
  display_price_paisa: number;
  image_urls: string[];
  /** One optional video; the link comes with a single listing. */
  video_seconds?: number | null;
  video_url?: string | null;
  status: 'DRAFT' | 'PENDING_REVIEW' | 'ACTIVE' | 'PAUSED' | 'ENDED' | 'REJECTED';
  moderation_state: string;
  moderation_reason: string | null;
  terms: Terms | null;
  terms_version: number;
  /** `?results=true`: the last 30 days, who sells it now and what is left. */
  results?: ListingResults;
}

export interface ListingResults {
  days: number;
  orders: number;
  delivered: number;
  sales_paisa: number;
  /** The first few faces; `creators_count` is all of them. */
  creators: { name: string; handle: string | null; avatar_url: string | null }[];
  creators_count: number;
  /** `null`: the shop does not count this product's stock. */
  stock: number | null;
}

export interface MarketSettings {
  joined: boolean;
  terms_version: string;
  /** The shop's default deal (Settings → Deal defaults). */
  default_terms?: Terms;
  /** Q-1 (a72001): who approves applications on NEW listings. */
  default_deal_mode?: 'OPEN' | 'APPROVAL';
  /** Q-1 (a72001): the note on every creator statement ("Paying creators"). */
  payout_note?: string | null;
  public_page_enabled: boolean;
  public_slug: string | null;
  public_name: string | null;
  /** WP-M2.3: a WhatsApp number is saved (never sent back). */
  whatsapp_set?: boolean;
  messenger_page_ref?: string | null;
  /** Network-first P5 (a70001): the shop profile creators see. */
  about_en?: string | null;
  about_bn?: string | null;
  shop_category?: string | null;
  facebook_page?: string | null;
  website?: string | null;
  city?: string | null;
  logo_set?: boolean;
  cover_set?: boolean;
  logo_url?: string | null;
  cover_url?: string | null;
  /** How ready the shop page is, by the rule of Home (absent from an older API). */
  setup?: import('./shop-setup').ShopSetup;
}

export interface AdviceInputs {
  price_paisa: number;
  cost_paisa: number;
  delivery_charge_paisa: number;
  cod_fee_paisa: number;
  return_loss_paisa: number;
  delivery_rate: number;
  fee_share: number;
  estimated: string[];
}

export interface Advice {
  suggested_low_bps: number;
  suggested_bps: number;
  suggested_high_bps: number;
  profit_per_delivered_paisa: number;
  break_even_delivery_rate: number | null;
  inputs: AdviceInputs;
}

export interface CreatorProfileView {
  avatar_url?: string | null;
  handle: string | null;
  display_name: string;
  bio_en: string | null;
  bio_bn: string | null;
  niches: string[];
  audience_districts: string[];
  next_step: 'HANDLE' | 'NICHES' | 'CHANNELS' | 'DISTRICTS' | 'TERMS' | 'DONE';
  terms_version: string;
  /** `false`: a test account, whose page the public site never shows (absent from an older API). */
  public_page?: boolean;
  /** Their own intro video (absent from an older API). `REMOVED`: staff took it off. */
  intro?: OwnIntro | null;
  /** Whether they may add one now. */
  intro_enabled?: boolean;
}

export interface OwnIntro {
  /** The video on YouTube; `null` once staff took it off. */
  youtube_id: string | null;
  state: 'LIVE' | 'HELD' | 'REMOVED';
}

export interface Niche {
  slug: string;
  name_en: string;
  name_bn: string;
}

export const nicheOptions = (niches: readonly Niche[] | undefined, locale: string) =>
  (niches ?? []).map((niche) => ({ value: niche.slug, label: locale === 'bn' ? niche.name_bn : niche.name_en }));

/** What the profile form may change (the API's own names). */
export type ProfileDraft = Pick<CreatorProfileView, 'display_name' | 'niches' | 'audience_districts'> & {
  handle: string;
  bio_en: string;
  bio_bn: string;
};

const sameList = (a: readonly string[], b: readonly string[]) => a.length === b.length && a.every((item) => b.includes(item));

/**
 * Only what the creator changed: a handle can change once in 30 days, and an old profile
 * may have fewer niches than the rule asks today, so an untouched field is never sent.
 */
export function profileChanges(saved: CreatorProfileView, draft: ProfileDraft): Partial<ProfileDraft> {
  const changes: Partial<ProfileDraft> = {};
  const handle = draft.handle.trim().replace(/^@/, '');
  if (handle && handle !== (saved.handle ?? '')) changes.handle = handle;
  if (draft.display_name !== saved.display_name) changes.display_name = draft.display_name;
  if (draft.bio_en !== (saved.bio_en ?? '')) changes.bio_en = draft.bio_en;
  if (draft.bio_bn !== (saved.bio_bn ?? '')) changes.bio_bn = draft.bio_bn;
  if (!sameList(draft.niches, saved.niches)) changes.niches = draft.niches;
  if (!sameList(draft.audience_districts, saved.audience_districts)) changes.audience_districts = draft.audience_districts;
  return changes;
}

export interface ChannelView {
  id: string;
  platform: string;
  url: string;
  followers_declared: number;
  followers_verified: number | null;
  verified: boolean;
}

export const CHANNEL_PLATFORMS = [
  'FACEBOOK_PAGE',
  'FACEBOOK_PROFILE',
  'INSTAGRAM',
  'TIKTOK',
  'YOUTUBE',
  'WHATSAPP_CHANNEL',
] as const;

/** The 64 districts as the API spells them (`app.orders.parser.districts`). */
export const DISTRICTS = [
  'Dhaka', 'Faridpur', 'Gazipur', 'Gopalganj', 'Kishoreganj', 'Madaripur', 'Manikganj', 'Munshiganj',
  'Narayanganj', 'Narsingdi', 'Rajbari', 'Shariatpur', 'Tangail', 'Bandarban', 'Brahmanbaria', 'Chandpur',
  'Chattogram', "Cox's Bazar", 'Cumilla', 'Feni', 'Khagrachhari', 'Lakshmipur', 'Noakhali', 'Rangamati',
  'Bagerhat', 'Chuadanga', 'Jashore', 'Jhenaidah', 'Khulna', 'Kushtia', 'Magura', 'Meherpur', 'Narail',
  'Satkhira', 'Bogura', 'Joypurhat', 'Naogaon', 'Natore', 'Chapainawabganj', 'Pabna', 'Rajshahi',
  'Sirajganj', 'Dinajpur', 'Gaibandha', 'Kurigram', 'Lalmonirhat', 'Nilphamari', 'Panchagarh', 'Rangpur',
  'Thakurgaon', 'Jamalpur', 'Mymensingh', 'Netrokona', 'Sherpur', 'Habiganj', 'Moulvibazar', 'Sunamganj',
  'Sylhet', 'Barguna', 'Barishal', 'Bhola', 'Jhalokati', 'Patuakhali', 'Pirojpur',
] as const;

export const DISTRICT_OPTIONS = DISTRICTS.map((name) => ({ value: name, label: name }));

/** Seller margin per delivered order at `rateBps` (spec Appendix A.1, same as the API). */
export function profitAt(inputs: AdviceInputs, rateBps: number): number {
  const commission = Math.floor((inputs.price_paisa * rateBps) / 10_000);
  const fee = Math.round(commission * inputs.fee_share);
  return inputs.price_paisa - inputs.cost_paisa - commission - fee - inputs.delivery_charge_paisa - inputs.cod_fee_paisa;
}

/** `d* = r / (Md + r)`, or `null` when no delivery rate breaks even. */
export function breakEvenAt(inputs: AdviceInputs, rateBps: number): number | null {
  const margin = profitAt(inputs, rateBps);
  return margin > 0 ? inputs.return_loss_paisa / (margin + inputs.return_loss_paisa) : null;
}

/** What a creator earns per delivered unit at the display price. */
export function creatorEarns(pricePaisa: number, rateBps: number): number {
  return Math.floor((pricePaisa * rateBps) / 10_000);
}
