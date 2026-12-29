// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
// Step 2.5: the only copy of this page; the app answers its address with a 301 to ecomsbd.com.
import type { Metadata } from 'next';

import { siteMetadata } from '@/components/site/metadata';
import { EarnPage } from '@/components/site/RolePages';
import { siteCopy } from '@/lib/site-copy';
import { payoutMeta } from '@/lib/site-static';

export const metadata: Metadata = siteMetadata('/earn', 'bn', payoutMeta(siteCopy.bn.earnPage.meta, siteCopy.bn.payout.earnMeta, 'bn'));

/** A creator's invite (`?ref=`) is read in the browser (`EarnRef` in `components/site/live.tsx`). */
export default function Page() {
  return <EarnPage locale="bn" refCode={null} />;
}
