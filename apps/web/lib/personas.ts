import type { Me, NetworkStatus, ShopSummary } from './me.ts';
import { workspaceKind } from './me.ts';

/**
 * WP "Two personas, one key": a seller and a creator work in two different
 * shells on one sign-in. Browsing the network is open; acting (invite, hire,
 * message, publish, apply, bid) waits for support's approval of the workspace.
 * Pure helpers, so the rules are tested without a browser.
 */

/** `GET /v1/network/access`. */
export interface NetworkAccess {
  kind: 'SELLER' | 'CREATOR';
  status: NetworkStatus;
  approved: boolean;
  requested_at: string | null;
  note: string | null;
  decided_at: string | null;
  reason: string | null;
  browse_open: boolean;
  invited: boolean;
  checklist?: { profile_complete: boolean; channel_connected: boolean; rate_card: boolean };
  strength?: { score: number; bucket: string; missing: StrengthPart[] };
  /** R2 R3: verification replaces "request access" (same column). Old APIs omit it. */
  verification?: Verification;
  public_stats?: { followers: boolean; median_views: boolean };
}

export type VerificationState = 'NOT_SUBMITTED' | 'IN_REVIEW' | 'VERIFIED' | 'NEEDS_CHANGES';

export type VerificationItem =
  | 'shop_name' | 'category' | 'phone' | 'page_or_website' | 'logo'
  | 'name' | 'handle' | 'niche' | 'city' | 'channel' | 'receive_method';

export interface Verification {
  state: VerificationState;
  missing: VerificationItem[];
  reason: string | null;
}

/** R2 R3: the checklist per kind, in the order shown (the API's order). */
export const VERIFY_ITEMS: Record<'SELLER' | 'CREATOR', VerificationItem[]> = {
  SELLER: ['shop_name', 'category', 'phone', 'page_or_website', 'logo'],
  CREATOR: ['name', 'handle', 'niche', 'city', 'channel', 'receive_method'],
};

/** Where each item is fixed, inside its own app (R5). */
export const VERIFY_HREF: Record<VerificationItem, string> = {
  shop_name: '/creators/shop-profile',
  category: '/creators/shop-profile',
  phone: '/creators/shop-profile',
  page_or_website: '/creators/shop-profile',
  logo: '/creators/shop-profile',
  name: '/studio/profile',
  handle: '/studio/profile',
  niche: '/studio/profile',
  city: '/studio/profile',
  channel: '/studio/channels',
  receive_method: '/studio/settings?s=receive',
};

/** The verification card's home in Settings, per kind ("Verify your account" links here). */
export function verifyHref(kind: 'SELLER' | 'CREATOR' | null | undefined): string {
  return kind === 'CREATOR' ? '/studio/settings?s=verification' : '/creators/account?s=verification';
}

/** The state from `/network/access`, falling back to the status for an old API. */
export function verificationState(access: Pick<NetworkAccess, 'status' | 'verification'>): VerificationState {
  if (access.verification) return access.verification.state;
  return ({ NONE: 'NOT_SUBMITTED', REQUESTED: 'IN_REVIEW', APPROVED: 'VERIFIED', DECLINED: 'NEEDS_CHANGES' } as const)[
    access.status
  ];
}

export type StrengthPart = 'profile' | 'photo' | 'bio' | 'links' | 'channel' | 'rate_card' | 'media_kit' | 'videos';

/**
 * What an action button shows. The API is the truth: a capability that is on
 * for the workspace (`market_available`, `hire_available`) is `open`. Off, the
 * button says why: `request` (ask for network access), `pending` or
 * `declined` (support has the request, or said no; the shop may ask again),
 * or `closed` (approved, but the platform has not switched this part on for
 * anyone yet), said plainly.
 */
export type Gate = 'open' | 'request' | 'pending' | 'declined' | 'closed';

export function gateFor(status: NetworkStatus | undefined, available: boolean): Gate {
  if (available) return 'open';
  switch (status) {
    case 'APPROVED':
      return 'closed';
    case 'REQUESTED':
      return 'pending';
    case 'DECLINED':
      return 'declined';
    default:
      return 'request';
  }
}

/** The gate for the active workspace and one capability (`hire_available`, `market_available`). */
export function meGate(me: Me | null, available: boolean | undefined): Gate {
  return gateFor(me?.network_status, available === true);
}

/**
 * R2 R3: a creator acts towards shops (take or apply to a deal, message) once
 * the Studio is verified; the API refuses the same.
 */
export function creatorActs(me: Me | null): boolean {
  return me?.network_status === 'APPROVED';
}

/** Where a strength part is fixed in the Studio. */
export const STRENGTH_HREF: Record<StrengthPart, string> = {
  profile: '/studio/profile',
  photo: '/studio/profile',
  bio: '/studio/profile',
  links: '/studio/profile',
  channel: '/studio/channels',
  videos: '/studio/channels',
  rate_card: '/studio/rate-card',
  media_kit: '/studio/rate-card',
};

/** The avatar menu's persona entries for this person. */
export interface PersonaLinks {
  /** R2: switch to the other kind (a tenant to switch to, and its name for the label). */
  switchTo: { kind: 'SELLER' | 'CREATOR'; tenantId: string; name: string } | null;
  /** A seller without a Studio: "Become a creator" (makes the Studio, then switches). */
  createCreator: boolean;
  /** A creator without a shop: "Open a shop". */
  openShop: boolean;
}

export function personaLinks(me: Me | null, current: ShopSummary | null | undefined): PersonaLinks {
  if (!me) return { switchTo: null, createCreator: false, openShop: false };
  const active = workspaceKind(current ?? undefined);
  const shops = me.tenants.filter((t) => workspaceKind(t) === 'SELLER');
  const studio = me.tenants.find((t) => workspaceKind(t) === 'CREATOR');
  if (active === 'CREATOR') {
    const shop = shops.find((s) => s.id === me.last_tenant_id) ?? shops[0];
    return {
      switchTo: shop ? { kind: 'SELLER', tenantId: shop.id, name: shop.name } : null,
      createCreator: false,
      openShop: !shop,
    };
  }
  return {
    switchTo: studio ? { kind: 'CREATOR', tenantId: studio.id, name: studio.name } : null,
    createCreator: !studio,
    openShop: false,
  };
}

/** `?invite=` from a shop's invite link, kept across sign-in like `?ref=`. */
const INVITE_KEY = 'ecomsbd.network.invite';
type Store = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;

export function rememberInvite(search: string, store: Store | null): string | null {
  const raw = new URLSearchParams(search).get('invite');
  const clean = raw && /^[0-9a-f]{32}\.[0-9A-Za-z_-]{8,64}$/.test(raw) ? raw : null;
  if (clean && store) store.setItem(INVITE_KEY, clean);
  return clean ?? store?.getItem(INVITE_KEY) ?? null;
}

export function forgetInvite(store: Store | null): void {
  store?.removeItem(INVITE_KEY);
}

/** The sidebar entry a Studio sub-page belongs to (My work, Profile). */
export const NAV_ALIASES: Record<string, string> = {
  '/studio/deals': '/studio/work',
  '/studio/hires': '/studio/work',
  '/studio/disputes': '/studio/earnings',
  '/studio/channels': '/studio/profile',
  '/studio/rate-card': '/studio/profile',
  '/studio/level': '/studio/profile',
  '/studio/overlays': '/studio/work',
  '/creators/hire': '/creators/explore',
  '/creators/profile': '/creators/explore',
  '/creators/applications': '/creators/deals',
  '/creators/contracts': '/creators/deals',
  '/creators/disputes': '/creators/money',
  '/creators/reviews': '/creators/shop-profile',
  '/creators/settings': '/creators/account',
  '/creators/overlays': '/creators/hires',
};

export function navPath(pathname: string): string {
  for (const [from, to] of Object.entries(NAV_ALIASES)) {
    if (pathname === from || pathname.startsWith(`${from}/`)) return to;
  }
  return pathname;
}

export const personasEn = {
  'nav.exploreCreators': 'Explore creators',
  'nav.messages': 'Messages',
  'nav.settingsGroup': 'Settings',
  'nav.creatorStudio': 'Creator',
  'nav.opportunities': 'Opportunities',
  'nav.brands': 'Brands',
  'nav.myWork': 'My work',
  'nav.earnings': 'Earnings',
  'nav.profile': 'Profile',
  'studio.brandName': 'ecomsbd Creator',
  'studio.tagline': 'by ecomsbd',
  'persona.toCreator': 'Switch to Creator',
  'persona.toSeller': 'Switch to {shop}',
  'persona.createCreator': 'Become a creator',
  'persona.openShop': 'Open a shop',
  'net.pending': 'In review',
  'net.pendingBody':
    'Staff are checking your account by hand. Keep building your profile; you will get a notice when it is done.',
  'net.declined': 'Needs changes',
  'net.declinedBody': 'Staff asked for changes: {reason}. Make them, then submit again.',
  'net.closed': 'Not open yet',
  'net.closedBody':
    'Your account is verified. This part of the network is not switched on yet; it opens for everyone at once.',
  'net.verify': 'Verify your account to use this',
  'net.verifyOpen': 'Open the checklist',
  'net.v.title': 'Verification',
  'net.v.NOT_SUBMITTED': 'Not verified yet',
  'net.v.IN_REVIEW': 'In review',
  'net.v.VERIFIED': 'Verified',
  'net.v.NEEDS_CHANGES': 'Needs changes',
  'net.v.body': 'Finish the checklist, then submit. Staff check every account by hand.',
  'net.v.verifiedBody': 'Your account is verified. Everything in the network is open to you.',
  'net.v.submit': 'Submit for verification',
  'net.v.finishFirst': 'Finish {n} more on the list to submit.',
  'net.v.submitted': 'Submitted. Staff will check it and you will get a notice.',
  'net.v.ownerOnly': 'The shop owner or a manager submits for verification.',
  'net.v.item.shop_name': 'Shop name',
  'net.v.item.category': 'Category',
  'net.v.item.phone': 'Phone or WhatsApp number',
  'net.v.item.page_or_website': 'Facebook page or website',
  'net.v.item.logo': 'Logo',
  'net.v.item.name': 'Your name',
  'net.v.item.handle': 'Handle',
  'net.v.item.niche': 'Niche',
  'net.v.item.city': 'Main audience district',
  'net.v.item.channel': 'A channel link or a connected channel',
  'net.v.item.receive_method': 'A receive method (bKash, Nagad or bank)',
  'net.cardTitle': 'Verify your account',
  'net.cardBody':
    'Browse creators, build your profile, draft deals and shortlist now. Publishing, inviting, hiring, messaging and appearing in search need a verified account.',
  'net.approvedTitle': 'Your account is verified',
  'net.draftDeal': 'Draft a listing',
  'net.empty.deals': 'No deals yet',
  'net.empty.dealsHint':
    'A deal pays creators a commission on delivered orders. Publishing one needs a verified account.',
  'net.empty.campaigns': 'No campaigns yet',
  'net.empty.campaignsHint':
    'A campaign brief invites many creators to apply or bid. Publishing one needs a verified account.',
  'net.empty.hires': 'No hires yet',
  'net.empty.hiresHint': 'Hire a creator for a piece of work from their rate card. Hiring needs a verified account.',
  'net.empty.messages': 'No messages yet',
  'net.empty.messagesHint': 'Messages with creators open with a verified account, once you have a deal or a hire.',
  'net.empty.analytics': 'No numbers yet',
  'net.empty.analyticsHint': 'Here you see which creators and posts bring orders and what each ৳ gives back. It opens with a verified account.',
  'net.empty.payments': 'No payments yet',
  'net.empty.paymentsHint':
    'Weekly creator statements, ecomsbd fees and disputes show here once your account is verified and creators sell for you.',
  'net.exploreCta': 'Explore creators',
  'net.cr.fix': 'Open',
  'net.cr.done': 'Done',
  'net.cr.locked': 'After verification',
  'net.strength': 'Profile strength',
  'net.strengthScore': '{score} of 100',
  'net.strength.profile': 'Name, niches and district',
  'net.strength.photo': 'Profile photo',
  'net.strength.bio': 'A short bio',
  'net.strength.links': 'Links to your pages',
  'net.strength.channel': 'A connected channel',
  'net.strength.rate_card': 'A published rate card',
  'net.strength.media_kit': 'A published media kit',
  'net.strength.videos': 'Three portfolio videos',
  'net.founding': 'Founding creators',
  'net.foundingHint': 'The first creators approved on ecomsbd.',
  'net.invite.title': 'Invite creators you work with',
  'net.invite.body':
    'Few creators are approved yet. Share your personal link: a creator who joins from it is marked as invited by your shop and reviewed first.',
  'net.invite.make': 'Get my link',
  'net.invite.copy': 'Copy',
  'net.invite.copied': 'Copied',
  'net.card.open': 'View profile',
  'net.card.from': 'from {price}',
  'net.p.save': 'Save',
  'net.p.saved': 'Saved',
  'net.p.invite': 'Invite to deal',
  'net.p.hire': 'Hire (package)',
  'net.p.message': 'Message',
  'net.p.notFound': 'This creator is not on the network.',
  'net.p.publicPage': 'Public page',
  'net.p.masked': 'Contact details stay hidden until you have a deal or a hire.',
  'net.p.source': 'Source',
  'net.p.noVideos': 'No videos yet.',
  'net.p.noRates': 'No packages yet. You can still send a custom offer once you have access.',
  'net.p.results': 'Results',
  'net.p.finished': 'Finished hires',
  'net.p.onTime': 'On time',
  'net.p.delivered': 'Delivered orders',
  'net.p.noResults': 'Results show once there are 5 finished hires.',
  'net.p.noReviews': 'Reviews show once 5 shops have written one.',
  'net.p.level': 'Level {n}',
  'np.tab.overview': 'Overview',
  'np.tab.videos': 'Videos',
  'np.tab.rates': 'Rate card',
  'np.tab.reviews': 'Reviews',
  'np.tab.results': 'Results',
  'net.brands.subtitle': 'Shops on ecomsbd that work with creators.',
  'net.brands.empty': 'No brands yet',
  'net.brands.emptyHint': 'Shops show here once support approves them for the network.',
  'net.brands.deals': '{n} active deals',
  'net.brands.campaigns': '{n} active campaigns',
  'net.brands.delivered': 'Delivered: {band}',
  'net.brands.paysOnTime': 'Pays on time',
  'net.brands.follow': 'Follow',
  'net.brands.following': 'Following',
  'net.brands.apply': 'Apply',
  'net.brands.message': 'Message',
  'net.brands.back': 'All brands',
  'net.brands.noActive': 'No open deals or campaigns right now.',
  'net.brands.rating': '★ {rating}',
  'net.home.subtitle': 'Your Studio at a glance.',
  'net.home.earnings': 'Earnings',
  'net.home.matched': 'Matched opportunities',
  'net.home.noMatches': 'No open opportunities match you yet.',
  'net.home.allOpportunities': 'All opportunities',
  'net.home.viewAsSeller': 'View as seller',
  'net.home.publicStats': 'Numbers on your public page',
  'net.home.showFollowers': 'Show follower counts',
  'net.home.showViews': 'Show median views',
  'net.home.savedStats': 'Saved.',
  'net.home.recommended': 'Creators to look at',
  'net.home.business': 'Business',
  'net.work.subtitle': 'Your deals and hires in one place.',
  'net.work.deals': 'Deals',
  'net.work.dealsHint': 'Commission deals you took and invitations from shops.',
  'net.work.hires': 'Hires',
  'net.work.hiresHint': 'Paid work from your rate card and campaigns.',
  'net.work.open': 'Open',
  'net.sect.overview': 'Overview',
  'net.sect.level': 'Level & reviews',
  'net.sect.channels': 'Channels',
  'net.sect.rateCard': 'Rate card',
  'nav.backTo': 'Back to {page}',
  'net.openShop.title': 'Open a shop',
  'net.openShop.subtitle': 'A shop of your own next to your Studio. Switch between them from the avatar menu.',
  'net.profile.subtitle': 'What shops see: your profile, channels, rate card and media kit.',
  'net.profile.channels': 'Connected accounts',
  'net.profile.rateCard': 'Rate card and media kit',
  'net.profile.level': 'Level',
  'net.profile.preview': 'Public preview',
} as const;

export type PersonasKey = keyof typeof personasEn;

export const personasBn: Record<PersonasKey, string> = {
  'nav.exploreCreators': 'ক্রিয়েটর খুঁজুন',
  'nav.messages': 'মেসেজ',
  'nav.settingsGroup': 'সেটিংস',
  'nav.creatorStudio': 'ক্রিয়েটর',
  'nav.opportunities': 'সুযোগ',
  'nav.brands': 'ব্র্যান্ড',
  'nav.myWork': 'আমার কাজ',
  'nav.earnings': 'আয়',
  'nav.profile': 'প্রোফাইল',
  'studio.brandName': 'ecomsbd ক্রিয়েটর',
  'studio.tagline': 'ecomsbd-এর',
  'persona.toCreator': 'ক্রিয়েটরে যান',
  'persona.toSeller': '{shop}-এ যান',
  'persona.createCreator': 'ক্রিয়েটর হোন',
  'persona.openShop': 'শপ খুলুন',
  'net.pending': 'যাচাই চলছে',
  'net.pendingBody': 'স্টাফরা হাতে আপনার অ্যাকাউন্ট যাচাই করছেন। প্রোফাইল তৈরি চালিয়ে যান; শেষ হলে নোটিশ পাবেন।',
  'net.declined': 'পরিবর্তন দরকার',
  'net.declinedBody': 'স্টাফরা কিছু পরিবর্তন চেয়েছেন: {reason}। পরিবর্তন করে আবার জমা দিন।',
  'net.closed': 'এখনো চালু হয়নি',
  'net.closedBody': 'আপনার অ্যাকাউন্ট ভেরিফায়েড। নেটওয়ার্কের এই অংশ এখনো চালু হয়নি; সবার জন্য একসাথে চালু হবে।',
  'net.verify': 'এটি ব্যবহার করতে অ্যাকাউন্ট ভেরিফাই করুন',
  'net.verifyOpen': 'চেকলিস্ট খুলুন',
  'net.v.title': 'ভেরিফিকেশন',
  'net.v.NOT_SUBMITTED': 'এখনো ভেরিফায়েড নয়',
  'net.v.IN_REVIEW': 'যাচাই চলছে',
  'net.v.VERIFIED': 'ভেরিফায়েড',
  'net.v.NEEDS_CHANGES': 'পরিবর্তন দরকার',
  'net.v.body': 'চেকলিস্ট শেষ করে জমা দিন। স্টাফরা প্রতিটি অ্যাকাউন্ট হাতে যাচাই করেন।',
  'net.v.verifiedBody': 'আপনার অ্যাকাউন্ট ভেরিফায়েড। নেটওয়ার্কের সবকিছু আপনার জন্য খোলা।',
  'net.v.submit': 'ভেরিফিকেশনের জন্য জমা দিন',
  'net.v.finishFirst': 'জমা দিতে তালিকার আরও {n}টি শেষ করুন।',
  'net.v.submitted': 'জমা হয়েছে। স্টাফরা যাচাই করবেন, আপনি নোটিশ পাবেন।',
  'net.v.ownerOnly': 'শপের মালিক বা ম্যানেজার ভেরিফিকেশনের জন্য জমা দেন।',
  'net.v.item.shop_name': 'শপের নাম',
  'net.v.item.category': 'ক্যাটাগরি',
  'net.v.item.phone': 'ফোন বা হোয়াটসঅ্যাপ নম্বর',
  'net.v.item.page_or_website': 'ফেসবুক পেজ বা ওয়েবসাইট',
  'net.v.item.logo': 'লোগো',
  'net.v.item.name': 'আপনার নাম',
  'net.v.item.handle': 'হ্যান্ডেল',
  'net.v.item.niche': 'নিশ',
  'net.v.item.city': 'প্রধান অডিয়েন্সের জেলা',
  'net.v.item.channel': 'একটি চ্যানেল লিংক বা যুক্ত চ্যানেল',
  'net.v.item.receive_method': 'টাকা নেওয়ার মাধ্যম (বিকাশ, নগদ বা ব্যাংক)',
  'net.cardTitle': 'আপনার অ্যাকাউন্ট ভেরিফাই করুন',
  'net.cardBody':
    'এখনই ক্রিয়েটর খুঁজুন, প্রোফাইল তৈরি করুন, ডিলের খসড়া আর শর্টলিস্ট রাখুন। প্রকাশ, ইনভাইট, হায়ার, মেসেজ আর সার্চে দেখা যেতে ভেরিফায়েড অ্যাকাউন্ট লাগে।',
  'net.approvedTitle': 'আপনার অ্যাকাউন্ট ভেরিফায়েড',
  'net.draftDeal': 'লিস্টিংয়ের খসড়া করুন',
  'net.empty.deals': 'এখনো কোনো ডিল নেই',
  'net.empty.dealsHint':
    'ডিলে ডেলিভারি হওয়া অর্ডারে ক্রিয়েটর কমিশন পান। ডিল প্রকাশ করতে ভেরিফায়েড অ্যাকাউন্ট লাগে।',
  'net.empty.campaigns': 'এখনো কোনো ক্যাম্পেইন নেই',
  'net.empty.campaignsHint':
    'ক্যাম্পেইন ব্রিফে অনেক ক্রিয়েটর আবেদন বা বিড করতে পারেন। প্রকাশ করতে ভেরিফায়েড অ্যাকাউন্ট লাগে।',
  'net.empty.hires': 'এখনো কোনো হায়ার নেই',
  'net.empty.hiresHint':
    'ক্রিয়েটরের রেট কার্ড থেকে কোনো কাজের জন্য হায়ার করুন। হায়ার করতে ভেরিফায়েড অ্যাকাউন্ট লাগে।',
  'net.empty.messages': 'এখনো কোনো মেসেজ নেই',
  'net.empty.messagesHint': 'অ্যাকাউন্ট ভেরিফায়েড হলে, কোনো ডিল বা হায়ার থাকলে ক্রিয়েটরদের সাথে মেসেজ খোলে।',
  'net.empty.analytics': 'এখনো কোনো হিসাব নেই',
  'net.empty.analyticsHint': 'কোন ক্রিয়েটর আর কোন পোস্ট অর্ডার আনে, প্রতি ৳-এ কত ফেরে, তা এখানে দেখবেন। অ্যাকাউন্ট ভেরিফায়েড হলে এটি খোলে।',
  'net.empty.payments': 'এখনো কোনো পেমেন্ট নেই',
  'net.empty.paymentsHint':
    'অ্যাকাউন্ট ভেরিফায়েড হলে আর ক্রিয়েটররা আপনার হয়ে বিক্রি করলে সাপ্তাহিক ক্রিয়েটর স্টেটমেন্ট, ecomsbd ফি আর বিরোধ এখানে দেখা যাবে।',
  'net.exploreCta': 'ক্রিয়েটর খুঁজুন',
  'net.cr.fix': 'খুলুন',
  'net.cr.done': 'হয়েছে',
  'net.cr.locked': 'ভেরিফিকেশনের পরে',
  'net.strength': 'প্রোফাইলের শক্তি',
  'net.strengthScore': '১০০-এর মধ্যে {score}',
  'net.strength.profile': 'নাম, নিশ আর জেলা',
  'net.strength.photo': 'প্রোফাইল ছবি',
  'net.strength.bio': 'ছোট পরিচিতি',
  'net.strength.links': 'আপনার পেজের লিংক',
  'net.strength.channel': 'যুক্ত চ্যানেল',
  'net.strength.rate_card': 'প্রকাশিত রেট কার্ড',
  'net.strength.media_kit': 'প্রকাশিত মিডিয়া কিট',
  'net.strength.videos': 'পোর্টফোলিওতে তিনটি ভিডিও',
  'net.founding': 'প্রথম দিকের ক্রিয়েটর',
  'net.foundingHint': 'ecomsbd-তে প্রথম অনুমোদিত ক্রিয়েটররা।',
  'net.invite.title': 'যাঁদের সাথে কাজ করেন, সেই ক্রিয়েটরদের ডাকুন',
  'net.invite.body':
    'এখনো অল্প ক্রিয়েটর অনুমোদিত। আপনার নিজের লিংক শেয়ার করুন: এই লিংক থেকে যোগ দেওয়া ক্রিয়েটরকে আপনার শপের আমন্ত্রিত হিসেবে আগে দেখা হবে।',
  'net.invite.make': 'আমার লিংক নিন',
  'net.invite.copy': 'কপি',
  'net.invite.copied': 'কপি হয়েছে',
  'net.card.open': 'প্রোফাইল দেখুন',
  'net.card.from': '{price} থেকে',
  'net.p.save': 'সেভ',
  'net.p.saved': 'সেভ হয়েছে',
  'net.p.invite': 'ডিলে ইনভাইট',
  'net.p.hire': 'হায়ার (প্যাকেজ)',
  'net.p.message': 'মেসেজ',
  'net.p.notFound': 'এই ক্রিয়েটর নেটওয়ার্কে নেই।',
  'net.p.publicPage': 'পাবলিক পেজ',
  'net.p.masked': 'ডিল বা হায়ার না হওয়া পর্যন্ত যোগাযোগের তথ্য লুকানো থাকে।',
  'net.p.source': 'উৎস',
  'net.p.noVideos': 'এখনো কোনো ভিডিও নেই।',
  'net.p.noRates': 'এখনো কোনো প্যাকেজ নেই। অ্যাক্সেস পেলে নিজের অফার পাঠাতে পারবেন।',
  'net.p.results': 'ফলাফল',
  'net.p.finished': 'শেষ হওয়া হায়ার',
  'net.p.onTime': 'সময়মতো',
  'net.p.delivered': 'ডেলিভারি হওয়া অর্ডার',
  'net.p.noResults': '৫টি হায়ার শেষ হলে ফলাফল দেখা যাবে।',
  'net.p.noReviews': '৫টি শপ রিভিউ দিলে এখানে দেখা যাবে।',
  'net.p.level': 'লেভেল {n}',
  'np.tab.overview': 'সারসংক্ষেপ',
  'np.tab.videos': 'ভিডিও',
  'np.tab.rates': 'রেট কার্ড',
  'np.tab.reviews': 'রিভিউ',
  'np.tab.results': 'ফলাফল',
  'net.brands.subtitle': 'ecomsbd-এর যেসব শপ ক্রিয়েটরদের সাথে কাজ করে।',
  'net.brands.empty': 'এখনো কোনো ব্র্যান্ড নেই',
  'net.brands.emptyHint': 'সাপোর্ট নেটওয়ার্কে অনুমোদন দিলে শপগুলো এখানে দেখা যাবে।',
  'net.brands.deals': '{n}টি চালু ডিল',
  'net.brands.campaigns': '{n}টি চালু ক্যাম্পেইন',
  'net.brands.delivered': 'ডেলিভারি: {band}',
  'net.brands.paysOnTime': 'সময়মতো পেমেন্ট করে',
  'net.brands.follow': 'ফলো',
  'net.brands.following': 'ফলো করছেন',
  'net.brands.apply': 'আবেদন',
  'net.brands.message': 'মেসেজ',
  'net.brands.back': 'সব ব্র্যান্ড',
  'net.brands.noActive': 'এখন কোনো খোলা ডিল বা ক্যাম্পেইন নেই।',
  'net.brands.rating': '★ {rating}',
  'net.home.subtitle': 'এক নজরে আপনার স্টুডিও।',
  'net.home.earnings': 'আয়',
  'net.home.matched': 'আপনার সাথে মেলে এমন সুযোগ',
  'net.home.noMatches': 'এখনো আপনার সাথে মেলে এমন খোলা সুযোগ নেই।',
  'net.home.allOpportunities': 'সব সুযোগ',
  'net.home.viewAsSeller': 'সেলারের চোখে দেখুন',
  'net.home.publicStats': 'পাবলিক পেজে যে সংখ্যা দেখাবে',
  'net.home.showFollowers': 'ফলোয়ার সংখ্যা দেখান',
  'net.home.showViews': 'মাঝামাঝি ভিউ দেখান',
  'net.home.savedStats': 'সেভ হয়েছে।',
  'net.home.recommended': 'দেখার মতো ক্রিয়েটর',
  'net.home.business': 'বিজনেস',
  'net.work.subtitle': 'আপনার ডিল আর হায়ার এক জায়গায়।',
  'net.work.deals': 'ডিল',
  'net.work.dealsHint': 'যেসব কমিশন ডিল নিয়েছেন আর শপের আমন্ত্রণ।',
  'net.work.hires': 'হায়ার',
  'net.work.hiresHint': 'রেট কার্ড আর ক্যাম্পেইন থেকে পাওয়া পেইড কাজ।',
  'net.work.open': 'খুলুন',
  'net.sect.overview': 'এক নজরে',
  'net.sect.level': 'লেভেল ও রিভিউ',
  'net.sect.channels': 'চ্যানেল',
  'net.sect.rateCard': 'রেট কার্ড',
  'nav.backTo': '{page}-এ ফিরে যান',
  'net.openShop.title': 'শপ খুলুন',
  'net.openShop.subtitle': 'স্টুডিওর পাশাপাশি নিজের একটি শপ। অ্যাভাটার মেনু থেকে দুটোর মধ্যে বদলান।',
  'net.profile.subtitle': 'শপরা যা দেখে: আপনার প্রোফাইল, চ্যানেল, রেট কার্ড আর মিডিয়া কিট।',
  'net.profile.channels': 'যুক্ত অ্যাকাউন্ট',
  'net.profile.rateCard': 'রেট কার্ড আর মিডিয়া কিট',
  'net.profile.level': 'লেভেল',
  'net.profile.preview': 'পাবলিক প্রিভিউ',
};
