// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
// Step 2.5: the only copy of the Bangla home page (ecomsbd.com/bn).
import type { Metadata } from 'next';

import { siteMetadata } from '@/components/site/metadata';
import { SiteHome } from '@/components/site/SiteHome';

export const metadata: Metadata = siteMetadata('/', 'bn');

export default function BanglaMarketingPage() {
  return <SiteHome locale="bn" />;
}
