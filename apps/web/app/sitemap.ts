import type { MetadataRoute } from 'next';

import { DEALS_LISTED } from '@/lib/site-static';

import { homeUrl, SITE_URL } from './ecomsbd/content';

/** The public pages in both languages; the workspace is not for search. */
export default function sitemap(): MetadataRoute.Sitemap {
  const home = { en: SITE_URL, bn: homeUrl.bn };
  const privacy = { en: `${SITE_URL}/privacy-policy`, bn: `${SITE_URL}/privacy-policy/bn` };
  const deletion = { en: `${SITE_URL}/account-deletion`, bn: `${SITE_URL}/account-deletion/bn` };
  const support = { en: `${SITE_URL}/ecomsbd-support`, bn: `${SITE_URL}/ecomsbd-support/bn` };
  const terms = { en: `${SITE_URL}/terms`, bn: `${SITE_URL}/terms/bn` };
  // V5 WP-M1.4: the ecomsbd Network's index pages (deal pages are linked from them), while
  // there is a deal to find (E9).
  const deals = { en: `${SITE_URL}/deals`, bn: `${SITE_URL}/bn/deals` };
  const earn = { en: `${SITE_URL}/earn`, bn: `${SITE_URL}/bn/earn` };
  // WP-S1b/S3: the public site's inner pages, each in both languages.
  const inner = ['/sell', '/fees', '/how-it-works', '/explore'].map((path) => ({
    en: `${SITE_URL}${path}`,
    bn: `${SITE_URL}/bn${path}`,
  }));
  return [
    { url: home.en, alternates: { languages: home } },
    { url: home.bn, alternates: { languages: home } },
    { url: support.en, alternates: { languages: support } },
    { url: support.bn, alternates: { languages: support } },
    { url: privacy.en, alternates: { languages: privacy } },
    { url: privacy.bn, alternates: { languages: privacy } },
    { url: deletion.en, alternates: { languages: deletion } },
    { url: deletion.bn, alternates: { languages: deletion } },
    { url: terms.en, alternates: { languages: terms } },
    { url: terms.bn, alternates: { languages: terms } },
    ...(DEALS_LISTED ? [deals.en, deals.bn].map((url) => ({ url, alternates: { languages: deals } })) : []),
    { url: earn.en, alternates: { languages: earn } },
    { url: earn.bn, alternates: { languages: earn } },
    ...inner.flatMap((page) => [
      { url: page.en, alternates: { languages: page } },
      { url: page.bn, alternates: { languages: page } },
    ]),
  ];
}
