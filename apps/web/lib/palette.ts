import type { IconName } from '../components/icons';
import type { StringKey } from './i18n';
import { navFor, QUICK_ACTIONS, type AppName, type NavGroup } from './nav.ts';

/**
 * R2 F3 (R4): search and quick actions belong to the app you are in. The Network
 * offers its own actions and one "Open Workstation" line, never the Workstation's
 * forms; the Studio its own; the Workstation keeps today's actions and pages.
 */

export interface PaletteAction {
  id: string;
  href: string;
  labelKey: StringKey;
  icon: IconName;
  permission?: string;
  /** Done in place instead of opening a page (the href is the fallback). */
  run?: 'copy-link';
}

export const NETWORK_ACTIONS: PaletteAction[] = [
  { id: 'post-deal', href: '/creators/deals/new', labelKey: 'pal.net.postDeal', icon: 'plus' },
  { id: 'invite', href: '/creators/applications?invite=', labelKey: 'pal.net.invite', icon: 'user' },
  { id: 'find', href: '/creators/explore', labelKey: 'pal.net.find', icon: 'search' },
  { id: 'new-creators', href: '/creators/explore?tab=new', labelKey: 'sf.tab.new', icon: 'user' },
  { id: 'analytics', href: '/analytics', labelKey: 'an.title', icon: 'insights' },
  { id: 'add-order', href: '/creators/deals?tab=orders&add=1', labelKey: 'pal.net.addOrder', icon: 'orders' },
  { id: 'payments', href: '/creators/money', labelKey: 'nav.payments', icon: 'money' },
  { id: 'shop-profile', href: '/creators/shop-profile', labelKey: 'nav.shopProfile', icon: 'store' },
  { id: 'settings', href: '/creators/account', labelKey: 'nav.settings', icon: 'settings' },
  { id: 'workstation', href: '/dashboard', labelKey: 'pal.openWorkstation', icon: 'apps' },
];

export const STUDIO_ACTIONS: PaletteAction[] = [
  { id: 'find-deals', href: '/studio/opportunities', labelKey: 'pal.st.findDeals', icon: 'search' },
  { id: 'copy-link', href: '/studio/profile', labelKey: 'pal.st.copyLink', icon: 'connections', run: 'copy-link' },
  { id: 'share-kit', href: '/studio#share-kit', labelKey: 'pal.st.shareKit', icon: 'campaigns' },
  { id: 'earnings', href: '/studio/earnings', labelKey: 'nav.earnings', icon: 'money' },
  { id: 'rate-card', href: '/studio/rate-card', labelKey: 'pal.st.rateCard', icon: 'document' },
  { id: 'settings', href: '/studio/settings', labelKey: 'nav.settings', icon: 'settings' },
];

export function paletteActions(app: AppName): PaletteAction[] {
  if (app === 'network') return NETWORK_ACTIONS;
  if (app === 'studio') return STUDIO_ACTIONS;
  return QUICK_ACTIONS;
}

/** The app's own pages, minus those an action already opens. */
export function palettePages(app: AppName): NavGroup[] {
  const taken = new Set(paletteActions(app).map((action) => action.href));
  return navFor(app).map((group) => ({ ...group, items: group.items.filter((item) => !taken.has(item.href)) }));
}

/** What the text search asks, per app (each is one bounded list call). */
export type SearchSource = 'creators' | 'deals' | 'creatorOrders' | 'studioDeals' | 'brands' | 'orders' | 'customers' | 'products';

export const PALETTE_SEARCH: Record<AppName, SearchSource[]> = {
  network: ['creators', 'deals', 'creatorOrders'],
  studio: ['studioDeals', 'brands'],
  workstation: ['orders', 'customers', 'products'],
};

/** Case-insensitive match in English or Bangla. */
export function matchesTerm(term: string, ...texts: (string | null | undefined)[]): boolean {
  const needle = term.trim().toLowerCase();
  return !needle || texts.some((text) => (text ?? '').toLowerCase().includes(needle));
}

export const paletteEn = {
  'pal.net.postDeal': 'Post a listing',
  'pal.net.invite': 'Invite creators',
  'pal.net.find': 'Find creators',
  'pal.net.addOrder': 'Add an order with a creator code',
  'pal.openWorkstation': 'Open Workstation',
  'pal.st.findDeals': 'Find deals',
  'pal.st.copyLink': 'Copy my link',
  'pal.st.copied': 'Your link is copied',
  'pal.st.private': 'This is a test profile. It has no public page, so its link was not copied.',
  'pal.st.copyFailed': 'Could not copy. Open your profile to copy the link.',
  'pal.st.shareKit': 'Share kit',
  'pal.st.rateCard': 'Rate card',
  'pal.creators': 'Creators',
  'pal.deals': 'Your deals',
  'pal.creatorOrders': 'Orders from creators',
  'pal.studioDeals': 'Deals',
  'pal.brands': 'Brands',
  'bell.title': 'Notifications',
  'bell.markAll': 'Mark all read',
  'bell.markRead': 'Mark read',
  'bell.seeAll': 'See all',
  'bell.empty': 'Nothing new here',
  'bell.failed': 'Could not load notifications',
  'inbox.emptySeller': 'Chats start when a creator applies to a deal, you invite one, or a hire begins.',
  'inbox.emptyCreator': 'Chats start when you apply to a deal, a shop invites you, or a hire begins.',
  'inbox.unread': '{n} unread',
  'inbox.back': '← All chats',
  'inbox.aboutDeal': 'About the deal',
  'inbox.aboutHire': 'About the hire',
  'inbox.openContext': 'Open',
  'hires.findCreator': 'Hire a creator',
  'hires.emptySeller': 'Find a creator, open their rate card and tap "Hire now", or post a brief and pick from the bids.',
  'hires.emptyCreator': 'Shops hire you from your rate card or from a brief you bid on. Keep your rate card up to date.',
  'campaigns.emptyHint': 'A brief tells creators what you need; they apply or bid, and you choose who to hire.',
} as const;

export type PaletteKey = keyof typeof paletteEn;

export const paletteBn: Record<PaletteKey, string> = {
  'pal.net.postDeal': 'লিস্টিং পোস্ট করুন',
  'pal.net.invite': 'ক্রিয়েটরদের আমন্ত্রণ জানান',
  'pal.net.find': 'ক্রিয়েটর খুঁজুন',
  'pal.net.addOrder': 'ক্রিয়েটর কোড দিয়ে অর্ডার যোগ করুন',
  'pal.openWorkstation': 'ওয়ার্কস্টেশন খুলুন',
  'pal.st.findDeals': 'ডিল খুঁজুন',
  'pal.st.copyLink': 'আমার লিংক কপি করুন',
  'pal.st.copied': 'আপনার লিংক কপি হয়েছে',
  'pal.st.private': 'এটি একটি টেস্ট প্রোফাইল। এর কোনো পাবলিক পেজ নেই, তাই লিংক কপি করা হয়নি।',
  'pal.st.copyFailed': 'কপি করা গেল না। লিংক কপি করতে প্রোফাইল খুলুন।',
  'pal.st.shareKit': 'শেয়ার কিট',
  'pal.st.rateCard': 'রেট কার্ড',
  'pal.creators': 'ক্রিয়েটর',
  'pal.deals': 'আপনার ডিল',
  'pal.creatorOrders': 'ক্রিয়েটরদের অর্ডার',
  'pal.studioDeals': 'ডিল',
  'pal.brands': 'ব্র্যান্ড',
  'bell.title': 'নোটিফিকেশন',
  'bell.markAll': 'সব পড়া হয়েছে',
  'bell.markRead': 'পড়া হয়েছে',
  'bell.seeAll': 'সব দেখুন',
  'bell.empty': 'এখানে নতুন কিছু নেই',
  'bell.failed': 'নোটিফিকেশন লোড করা গেল না',
  'inbox.emptySeller': 'কোনো ক্রিয়েটর ডিলে আবেদন করলে, আপনি কাউকে আমন্ত্রণ জানালে বা কোনো হায়ার শুরু হলে চ্যাট শুরু হয়।',
  'inbox.emptyCreator': 'আপনি কোনো ডিলে আবেদন করলে, কোনো শপ আমন্ত্রণ জানালে বা কোনো হায়ার শুরু হলে চ্যাট শুরু হয়।',
  'inbox.unread': '{n}টি অপঠিত',
  'inbox.back': '← সব চ্যাট',
  'inbox.aboutDeal': 'ডিল সম্পর্কে',
  'inbox.aboutHire': 'হায়ার সম্পর্কে',
  'inbox.openContext': 'খুলুন',
  'hires.findCreator': 'ক্রিয়েটর হায়ার করুন',
  'hires.emptySeller': 'ক্রিয়েটর খুঁজে তাঁর রেট কার্ড খুলে "এখনই হায়ার" চাপুন, অথবা একটি ব্রিফ পোস্ট করে বিড থেকে বেছে নিন।',
  'hires.emptyCreator': 'শপগুলো আপনার রেট কার্ড থেকে বা আপনার বিড করা ব্রিফ থেকে আপনাকে হায়ার করে। রেট কার্ড হালনাগাদ রাখুন।',
  'campaigns.emptyHint': 'ব্রিফে ক্রিয়েটরদের জানান আপনার কী দরকার; তাঁরা আবেদন বা বিড করবেন, আপনি বেছে নেবেন কাকে হায়ার করবেন।',
};
