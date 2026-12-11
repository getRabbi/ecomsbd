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
  public_stats?: { followers: boolean; median_views: boolean };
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
 * A creator acts towards shops (take or apply to a deal, message) unless
 * support has the Studio under review or declined it; the API refuses the same.
 */
export function creatorActs(me: Me | null): boolean {
  const status = me?.network_status ?? 'NONE';
  return status !== 'REQUESTED' && status !== 'DECLINED';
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

export type ChecklistKey = 'profile_complete' | 'channel_connected' | 'rate_card';
export const CHECKLIST: { key: ChecklistKey; href: string }[] = [
  { key: 'profile_complete', href: '/studio/profile' },
  { key: 'channel_connected', href: '/studio/channels' },
  { key: 'rate_card', href: '/studio/rate-card' },
];

/** The avatar menu's persona entries for this person. */
export interface PersonaLinks {
  /** Switch to the other kind (a tenant to switch to). */
  switchTo: { kind: 'SELLER' | 'CREATOR'; tenantId: string } | null;
  /** A seller without a Studio: "Create a creator profile". */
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
    return { switchTo: shop ? { kind: 'SELLER', tenantId: shop.id } : null, createCreator: false, openShop: !shop };
  }
  return {
    switchTo: studio ? { kind: 'CREATOR', tenantId: studio.id } : null,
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
  '/studio/disputes': '/studio/work',
  '/studio/channels': '/studio/profile',
  '/studio/rate-card': '/studio/profile',
  '/studio/level': '/studio/profile',
  '/studio/overlays': '/studio/work',
  '/creators/hire': '/creators/explore',
  '/creators/profile': '/creators/explore',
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
  'nav.creatorStudio': 'Creator Studio',
  'nav.opportunities': 'Opportunities',
  'nav.brands': 'Brands',
  'nav.myWork': 'My work',
  'nav.earnings': 'Earnings',
  'nav.profile': 'Profile',
  'studio.brandName': 'Creator Studio',
  'studio.tagline': 'by ecomsbd',
  'persona.toCreator': 'Switch to Creator Studio',
  'persona.toSeller': 'Switch to your shop',
  'persona.createCreator': 'Create a creator profile',
  'persona.openShop': 'Open a shop',
  'net.request': 'Request network access',
  'net.requestBody':
    'Support reviews each shop and creator before they can invite, hire, message or publish deals. Browsing stays open meanwhile.',
  'net.note': 'Note for support (optional)',
  'net.notePlaceholder': 'What you sell and who you want to work with',
  'net.send': 'Send request',
  'net.sent': 'Request sent. Support will review it; you will get an email and a notice.',
  'net.pending': 'Approval pending',
  'net.pendingBody': 'Support is reviewing your request. Keep browsing; you will get an email and a notice when it is decided.',
  'net.declined': 'Not approved',
  'net.declinedBody': 'Support did not approve the request ({reason}). You can ask again.',
  'net.requestAgain': 'Ask again',
  'net.closed': 'Not open yet',
  'net.closedBody': 'Your access is approved. This part of the network is not switched on yet; it opens for everyone at once.',
  'net.cardTitle': 'Work with creators',
  'net.cardBody':
    'Explore creators, open full profiles and save shortlists now. To invite, hire, message or publish deals, ask support for network access.',
  'net.approvedTitle': 'Network access approved',
  'net.empty.deals': 'No deals yet',
  'net.empty.dealsHint': 'A deal pays creators a commission on delivered orders. Publishing one needs network access.',
  'net.empty.campaigns': 'No campaigns yet',
  'net.empty.campaignsHint': 'A campaign brief invites many creators to apply or bid. Publishing one needs network access.',
  'net.empty.hires': 'No hires yet',
  'net.empty.hiresHint': "Hire a creator for a piece of work from their rate card. Hiring needs network access.",
  'net.empty.messages': 'No messages yet',
  'net.empty.messagesHint': 'Messages with creators open with network access, once you have a deal or a hire.',
  'net.exploreCta': 'Explore creators',
  'net.cr.pendingTitle': 'Approval pending',
  'net.cr.pendingBody':
    'Finish these while support reviews your Studio. Until it is approved you are not shown to shops, and you cannot apply, bid, take deals or message.',
  'net.cr.declinedBody': 'Support did not approve your Studio ({reason}). Improve your profile and ask again.',
  'net.cr.profile_complete': 'Profile complete',
  'net.cr.channel_connected': 'Channel connected',
  'net.cr.rate_card': 'Rate card published',
  'net.cr.fix': 'Open',
  'net.cr.done': 'Done',
  'net.cr.locked': 'After approval',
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
  'nav.creatorStudio': 'ক্রিয়েটর স্টুডিও',
  'nav.opportunities': 'সুযোগ',
  'nav.brands': 'ব্র্যান্ড',
  'nav.myWork': 'আমার কাজ',
  'nav.earnings': 'আয়',
  'nav.profile': 'প্রোফাইল',
  'studio.brandName': 'ক্রিয়েটর স্টুডিও',
  'studio.tagline': 'ecomsbd-এর',
  'persona.toCreator': 'ক্রিয়েটর স্টুডিওতে যান',
  'persona.toSeller': 'আপনার শপে যান',
  'persona.createCreator': 'ক্রিয়েটর প্রোফাইল খুলুন',
  'persona.openShop': 'শপ খুলুন',
  'net.request': 'নেটওয়ার্ক অ্যাক্সেস চান',
  'net.requestBody':
    'কোনো শপ বা ক্রিয়েটর ইনভাইট, হায়ার, মেসেজ বা ডিল প্রকাশ করার আগে সাপোর্ট তা দেখে নেয়। এর মধ্যে খুঁজে দেখা খোলা থাকে।',
  'net.note': 'সাপোর্টের জন্য নোট (ঐচ্ছিক)',
  'net.notePlaceholder': 'কী বিক্রি করেন, কাদের সাথে কাজ করতে চান',
  'net.send': 'অনুরোধ পাঠান',
  'net.sent': 'অনুরোধ পাঠানো হয়েছে। সাপোর্ট দেখে জানাবে; ইমেইল আর নোটিশ পাবেন।',
  'net.pending': 'অনুমোদনের অপেক্ষায়',
  'net.pendingBody': 'সাপোর্ট আপনার অনুরোধ দেখছে। খুঁজে দেখতে থাকুন; সিদ্ধান্ত হলে ইমেইল আর নোটিশ পাবেন।',
  'net.declined': 'অনুমোদন হয়নি',
  'net.declinedBody': 'সাপোর্ট অনুরোধটি অনুমোদন করেনি ({reason})। আবার চাইতে পারেন।',
  'net.requestAgain': 'আবার চান',
  'net.closed': 'এখনো চালু হয়নি',
  'net.closedBody': 'আপনার অ্যাক্সেস অনুমোদিত। নেটওয়ার্কের এই অংশ এখনো চালু হয়নি; সবার জন্য একসাথে চালু হবে।',
  'net.cardTitle': 'ক্রিয়েটরদের সাথে কাজ করুন',
  'net.cardBody':
    'এখনই ক্রিয়েটর খুঁজুন, পুরো প্রোফাইল দেখুন আর শর্টলিস্ট রাখুন। ইনভাইট, হায়ার, মেসেজ বা ডিল প্রকাশ করতে সাপোর্টের কাছে নেটওয়ার্ক অ্যাক্সেস চান।',
  'net.approvedTitle': 'নেটওয়ার্ক অ্যাক্সেস অনুমোদিত',
  'net.empty.deals': 'এখনো কোনো ডিল নেই',
  'net.empty.dealsHint': 'ডিলে ডেলিভারি হওয়া অর্ডারে ক্রিয়েটর কমিশন পান। ডিল প্রকাশ করতে নেটওয়ার্ক অ্যাক্সেস লাগে।',
  'net.empty.campaigns': 'এখনো কোনো ক্যাম্পেইন নেই',
  'net.empty.campaignsHint': 'ক্যাম্পেইন ব্রিফে অনেক ক্রিয়েটর আবেদন বা বিড করতে পারেন। প্রকাশ করতে নেটওয়ার্ক অ্যাক্সেস লাগে।',
  'net.empty.hires': 'এখনো কোনো হায়ার নেই',
  'net.empty.hiresHint': 'ক্রিয়েটরের রেট কার্ড থেকে কোনো কাজের জন্য হায়ার করুন। হায়ার করতে নেটওয়ার্ক অ্যাক্সেস লাগে।',
  'net.empty.messages': 'এখনো কোনো মেসেজ নেই',
  'net.empty.messagesHint': 'নেটওয়ার্ক অ্যাক্সেস পেলে, কোনো ডিল বা হায়ার থাকলে ক্রিয়েটরদের সাথে মেসেজ খোলে।',
  'net.exploreCta': 'ক্রিয়েটর খুঁজুন',
  'net.cr.pendingTitle': 'অনুমোদনের অপেক্ষায়',
  'net.cr.pendingBody':
    'সাপোর্ট আপনার স্টুডিও দেখার সময় এগুলো শেষ করুন। অনুমোদনের আগে শপরা আপনাকে দেখবে না, আর আবেদন, বিড, ডিল নেওয়া বা মেসেজ করা যাবে না।',
  'net.cr.declinedBody': 'সাপোর্ট আপনার স্টুডিও অনুমোদন করেনি ({reason})। প্রোফাইল ঠিক করে আবার চান।',
  'net.cr.profile_complete': 'প্রোফাইল সম্পূর্ণ',
  'net.cr.channel_connected': 'চ্যানেল যুক্ত',
  'net.cr.rate_card': 'রেট কার্ড প্রকাশিত',
  'net.cr.fix': 'খুলুন',
  'net.cr.done': 'হয়েছে',
  'net.cr.locked': 'অনুমোদনের পরে',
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
  'net.openShop.title': 'শপ খুলুন',
  'net.openShop.subtitle': 'স্টুডিওর পাশাপাশি নিজের একটি শপ। অ্যাভাটার মেনু থেকে দুটোর মধ্যে বদলান।',
  'net.profile.subtitle': 'শপরা যা দেখে: আপনার প্রোফাইল, চ্যানেল, রেট কার্ড আর মিডিয়া কিট।',
  'net.profile.channels': 'যুক্ত অ্যাকাউন্ট',
  'net.profile.rateCard': 'রেট কার্ড আর মিডিয়া কিট',
  'net.profile.level': 'লেভেল',
  'net.profile.preview': 'পাবলিক প্রিভিউ',
};
