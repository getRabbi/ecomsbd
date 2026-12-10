// WP "Static public site": this path in the static export (`SITE_BUILD=static`, `*.site.tsx`).
import type { Metadata } from 'next';

import { OrderShell } from '../../shells';
import { Shell } from '../../views';

/** Served for `/o/{slug}` (`_redirects`); the form posts to the Worker. Noindex until the public market launches. */
export const metadata: Metadata = { title: 'Order | ecomsbd', robots: { index: false, follow: false } };

export default function Page() {
  return (
    <Shell locale="en" path="/deals">
      <OrderShell locale="en" />
    </Shell>
  );
}
