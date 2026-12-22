// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
import type { Metadata } from 'next';

import { siteMetadata } from '@/components/site/metadata';
import { DEALS_LISTED } from '@/lib/site-static';

import { DealsShell } from '../../shells';
import { Shell } from '../../views';

/** `/bn/deals`: the deal list, read in the browser. Indexed only while there is a live deal (E9). */
const about = siteMetadata('/deals', 'bn', {
  title: 'ডিল | ecomsbd',
  description: 'বাংলাদেশি শপের পণ্য, যা ক্রিয়েটররা শেয়ার করেন। দাম আর শপ দেখুন, ক্যাশ অন ডেলিভারিতে অর্ডার করুন।',
});
export const metadata: Metadata = DEALS_LISTED ? about : { ...about, robots: { index: false, follow: false } };

export default function Page() {
  return (
    <Shell locale="bn" path="/deals">
      <DealsShell locale="bn" />
    </Shell>
  );
}
