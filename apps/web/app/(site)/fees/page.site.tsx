// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
// Step 2.5: the only copy of this page; the app answers its address with a 301 to ecomsbd.com.
import type { Metadata } from 'next';

import { FeesPage } from '@/components/site/FeesPage';
import { siteMetadata } from '@/components/site/metadata';
import { siteCopy } from '@/lib/site-copy';
import { payoutMeta } from '@/lib/site-static';

export const metadata: Metadata = siteMetadata('/fees', 'en', payoutMeta(siteCopy.en.feesPage.meta, siteCopy.en.payout.feesMeta, 'en'));

/** ecomsbd.com/fees: fees and plans, from the API's site config (WP-S1b). */
export default function Page() {
  return <FeesPage locale="en" />;
}
