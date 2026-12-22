// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
import type { Metadata } from 'next';

import { siteMetadata } from '@/components/site/metadata';
import { DEALS_LISTED } from '@/lib/site-static';

import { DealsShell } from '../shells';
import { Shell } from '../views';

/** `/deals`: the deal list, read in the browser. Indexed only while there is a live deal (E9). */
const about = siteMetadata('/deals', 'en', {
  title: 'Deals | ecomsbd',
  description: 'Products from Bangladeshi shops that creators share, with cash on delivery. See the price, the shop and how to order.',
});
export const metadata: Metadata = DEALS_LISTED ? about : { ...about, robots: { index: false, follow: false } };

export default function Page() {
  return (
    <Shell locale="en" path="/deals">
      <DealsShell locale="en" />
    </Shell>
  );
}
