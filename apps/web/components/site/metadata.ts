import type { Metadata } from 'next';

import { siteCopy, sitePath, type SiteLocale } from '@/lib/site-copy';

export const SITE_ORIGIN = 'https://ecomsbd.com';
/** WP-S2: the share card is the "Two doors" hero, in the page's language (1200×630, static). */
export function ogImage(locale: SiteLocale): string {
  return `/brand/og-${locale}.v2.jpg`;
}

/**
 * Search and share metadata for one public page in one language: canonical on
 * ecomsbd.com, hreflang for both languages, Open Graph and Twitter cards.
 */
export function siteMetadata(
  path: string,
  locale: SiteLocale,
  text: { title: string; description: string } = siteCopy[locale].meta,
): Metadata {
  const url = (l: SiteLocale) => `${SITE_ORIGIN}${sitePath(path, l)}`;
  return {
    metadataBase: new URL(SITE_ORIGIN),
    title: text.title,
    description: text.description,
    applicationName: 'ecomsbd',
    alternates: {
      canonical: url(locale),
      languages: { en: url('en'), bn: url('bn'), 'x-default': url('en') },
    },
    robots: { index: true, follow: true },
    openGraph: {
      type: 'website',
      url: url(locale),
      siteName: 'ecomsbd',
      title: text.title,
      description: text.description,
      locale: locale === 'bn' ? 'bn_BD' : 'en_US',
      alternateLocale: locale === 'bn' ? ['en_US'] : ['bn_BD'],
      images: [{ url: ogImage(locale), width: 1200, height: 630, alt: siteCopy[locale].meta.ogAlt }],
    },
    twitter: {
      card: 'summary_large_image',
      title: text.title,
      description: text.description,
      images: [{ url: ogImage(locale), alt: siteCopy[locale].meta.ogAlt }],
    },
  };
}
