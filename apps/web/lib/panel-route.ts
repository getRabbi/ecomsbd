/**
 * Where the staff panel lives (`app-worker/index.ts` runs this before Next.js).
 *
 * The panel's pages are the prerendered `/admin/*` routes of this app. Its public
 * address is `ADMIN_PATH`, a secret of the `ecomsbd-web` Worker, and nothing else:
 *
 * - `/{ADMIN_PATH}/…` is answered with the page of `/admin/…`;
 * - `/{ADMIN_PATH}/api/…` goes to the API's `/admin/…`, so the browser never
 *   calls the API host for staff work;
 * - `/admin…` itself is a 404, for pages and for client-side navigation alike;
 * - without `ADMIN_PATH` there is no panel at all.
 *
 * The pages read their address from the browser's own URL
 * (`components/admin/AdminConsole.tsx`), so the value is in no file, script or HTML.
 */

export type PanelEnv = { ADMIN_PATH?: string; API_BASE_URL?: string };

export type PanelRoute =
  /** Not about the panel: the request goes on untouched. */
  | { kind: 'other' }
  /** A page: render this internal path. `address` is where the browser sees it. */
  | { kind: 'page'; url: string; address: string | null }
  /** An API call: fetch this address. */
  | { kind: 'api'; url: string };

/** No route has this name, so Next.js answers it with the app's own 404. */
const NOWHERE = '/_no-such-page';
/** Too short to be anything but a mistake: the panel stays off. */
const ADDRESS = /^[a-z0-9-]{12,64}$/;

export function panelRoute(requestUrl: string, env: PanelEnv): PanelRoute {
  const url = new URL(requestUrl);
  const address = ADDRESS.test(env.ADMIN_PATH ?? '') ? `/${env.ADMIN_PATH}` : null;

  // The raw path, compared as it is: every other spelling is an unknown page. The
  // login in front of the panel is bound to the exact address too.
  if (address && (url.pathname === address || url.pathname.startsWith(`${address}/`))) {
    const rest = url.pathname.slice(address.length).replace(/\/+$/, '');
    if (rest === '/api' || rest.startsWith('/api/')) {
      if (!env.API_BASE_URL) return { kind: 'page', url: new URL(NOWHERE, url).href, address: null };
      return { kind: 'api', url: `${env.API_BASE_URL}/admin${rest.slice('/api'.length)}${url.search}` };
    }
    url.pathname = `/admin${rest}`;
    return { kind: 'page', url: url.href, address };
  }

  if (/^[\\/]*admin(?![a-z0-9_-])/i.test(decoded(url.pathname))) {
    return { kind: 'page', url: new URL(NOWHERE, url).href, address: null };
  }
  return { kind: 'other' };
}

/** Next.js redirects to the path it was asked for; the browser must stay at the panel's address. */
export function keepAddress(response: Response, address: string | null): Response {
  const to = response.headers.get('Location');
  if (!to || address === null) return response;
  const moved = to.replace(/^(https?:\/\/[^/]+)?\/admin(?=[/?#]|$)/, `$1${address}`);
  if (moved === to) return response;
  const out = new Response(response.body, response);
  out.headers.set('Location', moved);
  return out;
}

function decoded(path: string): string {
  try {
    return decodeURIComponent(path);
  } catch {
    return path;
  }
}

/** What an API call may carry on. No cookies: the API has no use for them. */
const FORWARDED = ['accept', 'content-type', 'cf-access-jwt-assertion', 'x-admin-token'];

export async function panelApi(request: Request, to: string, send: typeof fetch = fetch): Promise<Response> {
  const reading = request.method === 'GET' || request.method === 'HEAD';
  // The login in front of the panel is a cookie, so another site's page could make this browser
  // send a change. Browsers name the sender of every change; only the panel's own origin may.
  if (!reading && request.headers.get('Origin') !== new URL(request.url).origin) {
    return Response.json({ code: 'FORBIDDEN', message: 'Not sent from the panel' }, { status: 403, headers: PRIVATE });
  }
  const headers = new Headers();
  for (const name of FORWARDED) {
    const value = request.headers.get(name);
    if (value !== null) headers.set(name, value);
  }
  const body = reading ? undefined : await request.arrayBuffer();
  let answer: Response;
  try {
    answer = await send(to, { method: request.method, headers, body, redirect: 'manual' });
  } catch {
    return Response.json({ code: 'SERVICE_UNAVAILABLE', message: 'The API did not answer' }, { status: 502, headers: PRIVATE });
  }
  const out = new Response(answer.body, answer);
  for (const [name, value] of Object.entries(PRIVATE)) out.headers.set(name, value);
  return out;
}

const PRIVATE = { 'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex, nofollow', 'Referrer-Policy': 'no-referrer' };
