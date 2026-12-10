// WP "Static public site": `/robots.txt` in the static export, from `app/robots.ts`
// through Next's own serializer (metadata routes ignore `pageExtensions`).
import { resolveRobots } from 'next/dist/build/webpack/loaders/metadata/resolve-route-data';

import robots from '../robots';

export const dynamic = 'force-static';

export function GET() {
  return new Response(resolveRobots(robots()), { headers: { 'Content-Type': 'text/plain' } });
}
