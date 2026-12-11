// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
// Step 2.5: the only copy of this page; the app answers its address with a 301 to ecomsbd.com.
import type { Metadata } from 'next';

import { siteMetadata } from '@/components/site/metadata';
import { SellPage } from '@/components/site/RolePages';
import { siteCopy } from '@/lib/site-copy';

export const metadata: Metadata = siteMetadata('/sell', 'bn', siteCopy.bn.sellPage.meta);

/** ecomsbd.com/bn/sell: the seller page (WP-S3). */
export default function Page() {
  return <SellPage locale="bn" />;
}
