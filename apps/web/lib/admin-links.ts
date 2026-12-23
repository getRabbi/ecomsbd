/** Pilot prep: only http(s) links a creator typed become anchors in the admin console. */
export function safeHref(link: string): string | null {
  try {
    const url = new URL(link);
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : null;
  } catch {
    return null;
  }
}

/** Where the panel is, as the browser sees it: the first part of the path. No file names the address. */
export function panelBase(pathname: string): string {
  return `/${pathname.split('/')[1] ?? ''}`;
}

/**
 * Where the panel's API calls go: to `api` under the panel's own address, which its Worker
 * passes on. Only a local `next dev` shows the pages at `/admin`; it has no Worker, so the
 * calls go straight to the API.
 */
export function apiRoot(pathname: string, apiBaseUrl: string): { root: string; direct: boolean } {
  const base = panelBase(pathname);
  return base === '/admin' ? { root: `${apiBaseUrl}/admin`, direct: true } : { root: `${base}/api`, direct: false };
}
