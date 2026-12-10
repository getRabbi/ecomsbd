// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
import type { Metadata } from 'next';

import { StorefrontShell } from '../../shells';
import { Shell } from '../../views';

/** Served for `/@{handle}` and `/u/{handle}` (`_redirects`). Noindex until the public market launches. */
export const metadata: Metadata = { title: 'Creator | ecomsbd', robots: { index: false, follow: false } };

export default function Page() {
  return (
    <Shell locale="en" path="/deals">
      <StorefrontShell locale="en" />
    </Shell>
  );
}
