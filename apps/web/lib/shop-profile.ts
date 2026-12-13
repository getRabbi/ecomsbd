import type { MarketSettings } from './market.ts';

/**
 * Network-first P5: what makes a shop profile complete, in the order a creator
 * looks: logo, cover, name, about (EN and BN), category, city, Facebook page,
 * website. Each missing item is a link on Seller Home and on the page itself.
 */
export type ProfileItem = 'logo' | 'cover' | 'name' | 'about' | 'category' | 'city' | 'facebook' | 'website';

export const PROFILE_ITEMS: readonly ProfileItem[] = ['logo', 'cover', 'name', 'about', 'category', 'city', 'facebook', 'website'];

function filled(settings: MarketSettings, item: ProfileItem): boolean {
  switch (item) {
    case 'logo':
      return settings.logo_set === true;
    case 'cover':
      return settings.cover_set === true;
    case 'name':
      return Boolean(settings.public_name);
    case 'about':
      return Boolean(settings.about_en || settings.about_bn);
    case 'category':
      return Boolean(settings.shop_category);
    case 'city':
      return Boolean(settings.city);
    case 'facebook':
      return Boolean(settings.facebook_page);
    case 'website':
      return Boolean(settings.website);
  }
}

export function profileCompleteness(settings: MarketSettings | null | undefined): { percent: number; missing: ProfileItem[] } {
  if (!settings) return { percent: 0, missing: [...PROFILE_ITEMS] };
  const missing = PROFILE_ITEMS.filter((item) => !filled(settings, item));
  return { percent: Math.round(((PROFILE_ITEMS.length - missing.length) / PROFILE_ITEMS.length) * 100), missing };
}
