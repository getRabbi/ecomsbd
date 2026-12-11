// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
// Step 2.5: the only copy of this page; the app answers its address with a 301 to ecomsbd.com.
import type { Metadata } from 'next';

import { ExplorePage } from '@/components/site/ExplorePage';
import { siteMetadata } from '@/components/site/metadata';
import { siteCopy } from '@/lib/site-copy';

export const metadata: Metadata = siteMetadata('/explore', 'bn', siteCopy.bn.explorePage.meta);

/** The directory's closed state: the public market's pages come with SSR (a paid-plan trigger). */
export default function Page() {
  return <ExplorePage locale="bn" search={{}} />;
}
