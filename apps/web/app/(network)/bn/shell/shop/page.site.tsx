// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
import type { Metadata } from 'next';

import { ShopShell } from '../../../shells';
import { Shell } from '../../../views';

/** Served for `/bn/shop/{slug}` (`_redirects`). Noindex until the public market launches. */
export const metadata: Metadata = { title: 'দোকান | ecomsbd', robots: { index: false, follow: false } };

export default function Page() {
  return (
    <Shell locale="bn" path="/deals">
      <ShopShell locale="bn" />
    </Shell>
  );
}
