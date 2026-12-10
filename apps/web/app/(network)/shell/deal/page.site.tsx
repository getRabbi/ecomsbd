// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
import type { Metadata } from 'next';

import { DealShell } from '../../shells';
import { Shell } from '../../views';

/** Served for `/deals/{slug}` (`_redirects`). Noindex until the public market launches. */
export const metadata: Metadata = { title: 'Deal | ecomsbd', robots: { index: false, follow: false } };

export default function Page() {
  return (
    <Shell locale="en" path="/deals">
      <DealShell locale="en" />
    </Shell>
  );
}
