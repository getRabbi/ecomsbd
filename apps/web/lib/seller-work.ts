/** Work's tabs (Work.dc.html), apart from React so that they can be tested. */
export const SELLER_TABS = ['jobs', 'products', 'requests', 'finished'] as const;
export type SellerTab = (typeof SELLER_TABS)[number];

/** The tab of the address. A shop without paid jobs (D9) works with its products. */
export function sellerTab(value: string | null, jobs: boolean): SellerTab {
  const found = SELLER_TABS.find((tab) => tab === value);
  if (found && (jobs || (found !== 'jobs' && found !== 'finished'))) return found;
  return jobs ? 'jobs' : 'products';
}
