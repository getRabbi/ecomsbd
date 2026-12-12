// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
// Step 2.5: the only copy of this page; the app answers its address with a 301 to ecomsbd.com.
import type { Metadata } from 'next';

import { siteMetadata } from '@/components/site/metadata';
import { HowPage } from '@/components/site/RolePages';
import { siteCopy } from '@/lib/site-copy';

export const metadata: Metadata = siteMetadata('/how-it-works', 'bn', siteCopy.bn.howPage.meta);

/** ecomsbd.com/bn/how-it-works: both flows step by step (WP-S3). */
export default function Page() {
  return <HowPage locale="bn" />;
}
