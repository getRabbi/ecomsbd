import type { Metadata } from 'next';

import { siteMetadata } from '@/components/site/metadata';
import { SellPage } from '@/components/site/RolePages';
import { siteCopy } from '@/lib/site-copy';

export const metadata: Metadata = siteMetadata('/sell', 'en', siteCopy.en.sellPage.meta);

/** ecomsbd.com/sell: the seller page (WP-S3). */
export default function Page() {
  return <SellPage locale="en" />;
}
