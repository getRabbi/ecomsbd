// WP "Static public site": `/sitemap.xml` in the static export. Metadata routes
// (`app/sitemap.ts`) ignore `pageExtensions`, so this serves the same entries
// through Next's own serializer, byte for byte what the Next worker answers.
import { resolveSitemap } from 'next/dist/build/webpack/loaders/metadata/resolve-route-data';

import sitemap from '../sitemap';

export const dynamic = 'force-static';

export function GET() {
  return new Response(resolveSitemap(sitemap()), { headers: { 'Content-Type': 'application/xml' } });
}
