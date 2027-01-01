/**
 * Seller app final (D1): the menu has nine items, so some lists live on another page now.
 * Old addresses keep working from the routing layer (`next.config.ts` `redirects`, no
 * server render); their query travels along, so a link in an e-mail or a notice still
 * opens the same thing. Pages under a list (`/creators/deals/{id}`, `/creators/hires/{id}`,
 * `/creators/campaigns/new` …) keep their address.
 *
 * `when` is a query the old address must have; the first match wins.
 */
export const OLD_SELLER_ROUTES = [
  { from: '/creators', to: '/creators/explore' },
  { from: '/creators/discover', to: '/creators/explore' },
  { from: '/creators/hire', to: '/creators/profile' },
  { from: '/creators/deals', when: { tab: 'orders' }, to: '/creators/orders' },
  { from: '/creators/deals', to: '/creators/work?tab=products' },
  { from: '/creators/contracts', to: '/creators/work?tab=products&show=creators' },
  { from: '/creators/applications', to: '/creators/work?tab=requests' },
  { from: '/creators/hires', to: '/creators/work?tab=jobs' },
  { from: '/creators/campaigns', to: '/creators/work?tab=jobs&show=briefs' },
  { from: '/creators/disputes', to: '/creators/money?tab=disputes' },
  { from: '/creators/reviews', to: '/creators/shop-profile?show=reviews' },
  { from: '/creators/settings', to: '/creators/account?s=orders' },
  { from: '/settings', to: '/creators/account?s=orders' },
];

/** `next.config.ts` `redirects()`. */
export function oldSellerRedirects() {
  return OLD_SELLER_ROUTES.map(({ from, when, to }) => ({
    source: from,
    ...(when ? { has: Object.entries(when).map(([key, value]) => ({ type: 'query', key, value })) } : {}),
    destination: to,
    permanent: false,
  }));
}

/**
 * The same rule as a function: where an old address goes, with its query. The new page's
 * own words win over the same words in the old query, as in Next's redirects. For links
 * made in the browser (notices, the command palette) and for the tests.
 */
export function newSellerHref(href) {
  const [path, query = ''] = href.split('?');
  const params = new URLSearchParams(query);
  const clean = path.replace(/\/+$/, '') || '/';
  const route = OLD_SELLER_ROUTES.find(({ from, when }) => from === clean && Object.entries(when ?? {}).every(([key, value]) => params.get(key) === value));
  if (!route) return href;
  const [to, own = ''] = route.to.split('?');
  for (const key of Object.keys(route.when ?? {})) params.delete(key);
  const next = new URLSearchParams(own);
  for (const [key, value] of params) if (!next.has(key)) next.append(key, value);
  const text = next.toString();
  return text ? `${to}?${text}` : to;
}
