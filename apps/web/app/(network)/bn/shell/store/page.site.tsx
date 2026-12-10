// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
import type { Metadata } from 'next';

import { StorefrontShell } from '../../../shells';
import { Shell } from '../../../views';

/** Served for `/bn/@{handle}` and `/bn/u/{handle}` (`_redirects`). Noindex until the public market launches. */
export const metadata: Metadata = { title: 'ক্রিয়েটর | ecomsbd', robots: { index: false, follow: false } };

export default function Page() {
  return (
    <Shell locale="bn" path="/deals">
      <StorefrontShell locale="bn" />
    </Shell>
  );
}
