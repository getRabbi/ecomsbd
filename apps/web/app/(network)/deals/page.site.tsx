// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
import type { Metadata } from 'next';

import { DealsShell } from '../shells';
import { Shell } from '../views';

/** `/deals`: the deal list, read in the browser. Noindex until the public market launches. */
export const metadata: Metadata = { title: 'Deals | ecomsbd', robots: { index: false, follow: false } };

export default function Page() {
  return (
    <Shell locale="en" path="/deals">
      <DealsShell locale="en" />
    </Shell>
  );
}
