import type { Metadata } from 'next';

import { siteMetadata } from '@/components/site/metadata';
import { SiteHome } from '@/components/site/SiteHome';

export const metadata: Metadata = siteMetadata('/', 'bn');

/** The Bangla homepage: ecomsbd.com/bn (rewritten here). */
export default function BanglaMarketingPage() {
  return <SiteHome locale="bn" />;
}
