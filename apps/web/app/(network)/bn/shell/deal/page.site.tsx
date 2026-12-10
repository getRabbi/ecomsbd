// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
import type { Metadata } from 'next';

import { DealShell } from '../../../shells';
import { Shell } from '../../../views';

/** Served for `/bn/deals/{slug}` (`_redirects`). Noindex until the public market launches. */
export const metadata: Metadata = { title: 'ডিল | ecomsbd', robots: { index: false, follow: false } };

export default function Page() {
  return (
    <Shell locale="bn" path="/deals">
      <DealShell locale="bn" />
    </Shell>
  );
}
