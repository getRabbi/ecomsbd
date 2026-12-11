/**
 * The `ecomsbd-www` Worker (`wrangler.www.jsonc`): www.ecomsbd.com answers
 * every request, whatever the method, with a 301 to https://ecomsbd.com, same
 * path and query. Plain TypeScript, no assets and no bindings, so a www visit
 * costs well under a millisecond of CPU on the Workers Free plan, and www no
 * longer depends on the Next app or on a zone Redirect Rule.
 */

const APEX = 'https://ecomsbd.com';

/** The apex address for a www request: the host is fixed, only path and query carry over. */
export function apexLocation(requestUrl: string): string {
  const { pathname, search } = new URL(requestUrl);
  return `${APEX}${pathname}${search}`;
}

const worker = {
  fetch(request: Request): Response {
    return new Response(null, { status: 301, headers: { location: apexLocation(request.url) } });
  },
};

export default worker;
