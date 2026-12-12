// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
// Step 2.5: the only copy of the home page (ecomsbd.com/ and the App Store Marketing URL); the app's `/` stays the
// workspace entry (`page.tsx`).
import type { Metadata } from 'next';

import { siteMetadata } from '@/components/site/metadata';
import { SiteHome } from '@/components/site/SiteHome';

export const metadata: Metadata = siteMetadata('/', 'en');

export default function MarketingPage() {
  return <SiteHome locale="en" />;
}
