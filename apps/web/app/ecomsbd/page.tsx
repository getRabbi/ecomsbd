import type { Metadata } from 'next';

import { siteMetadata } from '@/components/site/metadata';
import { SiteHome } from '@/components/site/SiteHome';

export const metadata: Metadata = siteMetadata('/', 'en');

/**
 * The public homepage: ecomsbd.com/ (rewritten here) and the App Store
 * Marketing URL. WP-S1: server-rendered from the API's site config; the edge
 * caches the HTML for a minute (next.config.ts).
 */
export default function MarketingPage() {
  return <SiteHome locale="en" />;
}
