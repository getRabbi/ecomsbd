// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
// Step 2.5: the only copy of this page; the app answers its address with a 301 to ecomsbd.com.
import type { Metadata } from 'next';

import { FeesPage } from '@/components/site/FeesPage';
import { siteMetadata } from '@/components/site/metadata';
import { siteCopy } from '@/lib/site-copy';
import { payoutMeta } from '@/lib/site-static';

export const metadata: Metadata = siteMetadata('/fees', 'bn', payoutMeta(siteCopy.bn.feesPage.meta, siteCopy.bn.payout.feesMeta, 'bn'));

/** ecomsbd.com/bn/fees (WP-S1b). */
export default function Page() {
  return <FeesPage locale="bn" />;
}
