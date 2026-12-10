/**
 * STEP 3 (app Worker CPU, Workers Free plan = 10 ms per request): a workspace
 * detail page (`/customers/{id}`, …) is prerendered once, as `/customers/_shell`
 * (`generateStaticParams` in the segment's layout), and `next.config.ts`
 * rewrites every id to that shell (`afterFiles`, so static siblings such as
 * `/campaigns/new` win). OpenNext then answers from the prerendered files
 * instead of rendering on the server. The page reads its id from the address
 * bar (`lib/use-shell-param.ts`); its data was already fetched in the browser.
 *
 * The two placeholder catch-alls (`/creators/[...section]`,
 * `/studio/[...section]`) stay server-rendered: a catch-all rewrite would
 * overlap the detail rewrites under the same prefix.
 */

/** The value every shell segment is prerendered with. */
export const SHELL = '_shell';

/** Workspace detail routes served from their shell. No source matches another route's shell. */
export const SHELL_ROUTES = [
  { prefix: '/automation', param: 'id' },
  { prefix: '/campaigns', param: 'id' },
  { prefix: '/creators/campaigns', param: 'id' },
  { prefix: '/creators/hires', param: 'id' },
  { prefix: '/customers', param: 'id' },
  { prefix: '/integrations', param: 'id' },
  { prefix: '/procurement', param: 'id' },
  { prefix: '/studio/deals', param: 'slug' },
  { prefix: '/studio/hires', param: 'id' },
  { prefix: '/studio/opportunities', param: 'id' },
];

/** `generateStaticParams` of a shell segment. */
export function shellParams(param) {
  return [{ [param]: SHELL }];
}

/** `next.config.ts` `rewrites().afterFiles`: every id of a shell route → its shell. */
export function shellRewrites() {
  return SHELL_ROUTES.map(({ prefix, param }) => ({ source: `${prefix}/:${param}`, destination: `${prefix}/${SHELL}` }));
}

/** The id in `pathname` under `prefix` (`/customers/abc` → `abc`); null for the shell itself or another path. */
export function shellSegment(pathname, prefix) {
  if (typeof pathname !== 'string' || !pathname.startsWith(`${prefix}/`)) return null;
  const segment = pathname.slice(prefix.length + 1).split('/')[0];
  if (!segment || segment === SHELL) return null;
  try {
    return decodeURIComponent(segment);
  } catch {
    return segment;
  }
}
