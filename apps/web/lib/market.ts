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
export const MARKET_PUBLIC_ROUTES = ['deals', 'u', 'shop', 'o', 'go', 'earn'] as const;

/** Studio sections (spec §5.3), in nav order; `''` is the feed at `/studio`. */
export const STUDIO_SECTIONS = ['', 'deals', 'earnings', 'inbox', 'profile'] as const;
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
  'mkt.soonCreators': 'Your deals, creator discovery, contracts and statements will appear here.',
  'mkt.studioTitle': 'Creator Studio',
  'mkt.studioSubtitle': 'Take deals, share your link and earn on every delivered order.',
  'mkt.soonStudio': 'This part of your Studio is on its way.',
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
  'mkt.soonCreators': 'আপনার ডিল, ক্রিয়েটর খোঁজা, চুক্তি আর স্টেটমেন্ট এখানে দেখা যাবে।',
  'mkt.studioTitle': 'ক্রিয়েটর স্টুডিও',
  'mkt.studioSubtitle': 'ডিল নিন, লিংক শেয়ার করুন, প্রতিটি ডেলিভারি হওয়া অর্ডারে আয় করুন।',
  'mkt.soonStudio': 'স্টুডিওর এই অংশটি তৈরি হচ্ছে।',
};
