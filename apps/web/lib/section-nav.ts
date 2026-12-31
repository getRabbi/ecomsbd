import type { StringKey } from './i18n.ts';

/**
 * Q-7: where a page that is not on the menu belongs. The menu highlights the parent
 * (`navPath` in `lib/personas.ts`); the page itself says it too: every such page has a
 * "← Parent" link over its title, and a Studio section with several screens has tabs
 * under it (both in `PageHeader`).
 */
export interface Place {
  href: string;
  label: StringKey;
}

/** First match wins. A path ending in `/` is for the pages under it (one deal, one hire). */
const PARENTS: [string, Place][] = [
  ['/studio/opportunities/', { href: '/studio/opportunities', label: 'nav.opportunities' }],
  ['/studio/deals/', { href: '/studio/opportunities', label: 'nav.opportunities' }],
  ['/studio/hires/', { href: '/studio/hires', label: 'net.work.hires' }],
  ['/studio/deals', { href: '/studio/work', label: 'nav.myWork' }],
  ['/studio/hires', { href: '/studio/work', label: 'nav.myWork' }],
  ['/studio/overlays', { href: '/studio/work', label: 'nav.myWork' }],
  ['/studio/disputes', { href: '/studio/earnings', label: 'nav.earnings' }],
  ['/studio/level', { href: '/studio/profile', label: 'nav.profile' }],
  ['/studio/reviews', { href: '/studio/profile', label: 'nav.profile' }],
  ['/studio/channels', { href: '/studio/profile', label: 'nav.profile' }],
  ['/studio/rate-card', { href: '/studio/profile', label: 'nav.profile' }],
  ['/studio/open-shop', { href: '/studio', label: 'nav.home' }],
  ['/creators/deals/', { href: '/creators/deals', label: 'nav.creatorDeals' }],
  ['/creators/campaigns/', { href: '/creators/campaigns', label: 'nav.creatorCampaigns' }],
  ['/creators/hires/', { href: '/creators/hires', label: 'nav.creatorHires' }],
  ['/creators/hire', { href: '/creators/explore', label: 'nav.creators' }],
  ['/creators/profile', { href: '/creators/explore', label: 'nav.creators' }],
  ['/creators/overlays', { href: '/creators/hires', label: 'nav.creatorHires' }],
  ['/creators/disputes', { href: '/creators/money', label: 'nav.payments' }],
  ['/creators/settings', { href: '/creators/account', label: 'nav.settings' }],
];

export function parentOf(pathname: string): Place | null {
  const path = pathname.replace(/\/+$/, '');
  const found = PARENTS.find(([at]) => (at.endsWith('/') ? path.startsWith(at) : path === at));
  return found ? found[1] : null;
}

export type SectionName = 'profile' | 'work';

/** The screens of one Studio section, in the order people set them up. `PageHeader` shows them. */
export const SECTION_TABS: Record<SectionName, Place[]> = {
  profile: [
    { href: '/studio/profile', label: 'net.sect.overview' },
    { href: '/studio/channels', label: 'net.sect.channels' },
    { href: '/studio/rate-card', label: 'net.sect.rateCard' },
    { href: '/studio/level', label: 'net.sect.level' },
    { href: '/studio/reviews', label: 'nav.reviews' },
  ],
  work: [
    { href: '/studio/work', label: 'net.sect.overview' },
    { href: '/studio/deals', label: 'net.work.deals' },
    { href: '/studio/hires', label: 'net.work.hires' },
  ],
};

export function sectionTabsOf(pathname: string): SectionName | null {
  const path = pathname.replace(/\/+$/, '');
  const names = Object.keys(SECTION_TABS) as SectionName[];
  return names.find((name) => SECTION_TABS[name].some((tab) => tab.href === path)) ?? null;
}
