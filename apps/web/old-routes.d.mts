export interface OldRoute {
  from: string;
  when?: Record<string, string>;
  to: string;
}
export const OLD_SELLER_ROUTES: OldRoute[];
export function oldSellerRedirects(): {
  source: string;
  has?: { type: 'query'; key: string; value: string }[];
  destination: string;
  permanent: false;
}[];
export function newSellerHref(href: string): string;
