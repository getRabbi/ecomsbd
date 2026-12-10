// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
import type { Metadata } from 'next';

import { DealsShell } from '../../shells';
import { Shell } from '../../views';

/** `/bn/deals`: the deal list, read in the browser. Noindex until the public market launches. */
export const metadata: Metadata = { title: 'ডিল | ecomsbd', robots: { index: false, follow: false } };

export default function Page() {
  return (
    <Shell locale="bn" path="/deals">
      <DealsShell locale="bn" />
    </Shell>
  );
}
