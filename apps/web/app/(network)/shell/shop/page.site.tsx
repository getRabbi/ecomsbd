// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
import type { Metadata } from 'next';

import { ShopShell } from '../../shells';
import { Shell } from '../../views';

/** Served for `/shop/{slug}` (`_redirects`). Noindex until the public market launches. */
export const metadata: Metadata = { title: 'Shop | ecomsbd', robots: { index: false, follow: false } };

export default function Page() {
  return (
    <Shell locale="en" path="/deals">
      <ShopShell locale="en" />
    </Shell>
  );
}
