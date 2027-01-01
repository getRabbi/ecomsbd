import type { IconName } from '@/components/icons';

/**
 * The staff panel's pages, in the groups of its menu, and the work that waits on them.
 * `needs`: the permission a person must have to see the page (the API checks it again).
 */

export type MenuPage = { page: string; label: string; needs: string | null; waits?: QueueKey[] };
export type MenuGroup = { name: string; icon: IconName; pages: MenuPage[] };

export type QueueKey =
  | 'payments'
  | 'online_payments'
  | 'withdrawals'
  | 'held_payments'
  | 'verification'
  | 'early_access'
  | 'support'
  | 'feedback'
  | 'disputes'
  | 'hire_disputes'
  | 'listings'
  | 'briefs'
  | 'reviews'
  | 'today_cards'
  | 'intros'
  | 'commissions'
  | 'view_flags'
  | 'promotion_review'
  | 'couriers'
  | 'jobs'
  | 'webhooks';

export const MENU: MenuGroup[] = [
  { name: 'Home', icon: 'dashboard', pages: [{ page: '/', label: 'Home', needs: null }] },
  {
    name: 'Shops',
    icon: 'store',
    pages: [
      { page: '/shops', label: 'Shops', needs: 'admin.tenant_read' },
      { page: '/access-requests', label: 'Verification', needs: 'admin.pilot_manage', waits: ['verification'] },
      { page: '/early-access', label: 'Early access', needs: 'admin.pilot_manage', waits: ['early_access'] },
    ],
  },
  {
    name: 'Money',
    icon: 'money',
    pages: [
      { page: '/payments', label: 'Payments', needs: 'admin.billing_read', waits: ['payments'] },
      { page: '/payments/online', label: 'Online (EPS)', needs: 'admin.billing_read', waits: ['online_payments'] },
      { page: '/withdrawals', label: 'Withdrawals to send', needs: 'admin.billing_read', waits: ['withdrawals'] },
      { page: '/subscriptions', label: 'Plans', needs: 'admin.billing_read' },
      { page: '/pricing', label: 'Pricing Book', needs: 'admin.billing_read' },
      { page: '/promotions', label: 'Promotions', needs: 'admin.billing_read' },
      { page: '/coupons', label: 'Codes and credit', needs: 'admin.billing_read' },
      { page: '/promotions/review', label: 'Held discounts', needs: 'admin.billing_read', waits: ['promotion_review'] },
      { page: '/referrals', label: 'Referrals', needs: 'admin.billing_read' },
    ],
  },
  {
    name: 'Marketplace',
    icon: 'network',
    pages: [
      { page: '/disputes', label: 'Disputes', needs: 'admin.market_moderate', waits: ['disputes'] },
      { page: '/hire-disputes', label: 'Hire disputes', needs: 'admin.market_moderate', waits: ['hire_disputes'] },
      { page: '/moderation', label: 'Listings, Today, reviews', needs: 'admin.market_moderate', waits: ['listings', 'briefs', 'reviews', 'today_cards', 'intros'] },
      { page: '/commissions', label: 'Held commissions', needs: 'admin.market_moderate', waits: ['commissions'] },
      { page: '/view-flags', label: 'View counts to check', needs: 'admin.market_moderate', waits: ['view_flags'] },
      { page: '/market-money', label: 'Statements and invoices', needs: 'admin.ops_read', waits: ['held_payments'] },
      { page: '/matching', label: 'Matching', needs: 'admin.market_moderate' },
    ],
  },
  {
    name: 'Support',
    icon: 'inbox',
    pages: [
      { page: '/support', label: 'Cases', needs: 'admin.support_case_write', waits: ['support'] },
      { page: '/feedback', label: 'Feedback', needs: 'admin.support_case_write', waits: ['feedback'] },
    ],
  },
  {
    name: 'System',
    icon: 'settings',
    pages: [
      { page: '/flags', label: 'Flags', needs: 'admin.ops_read' },
      { page: '/jobs', label: 'Failed jobs', needs: 'admin.ops_read', waits: ['jobs', 'webhooks'] },
      { page: '/providers', label: 'SMS and calls', needs: 'admin.ops_read' },
      { page: '/couriers', label: 'Couriers', needs: 'admin.tenant_read', waits: ['couriers'] },
      { page: '/repairs', label: 'Repairs', needs: 'admin.repair_run' },
      { page: '/intake', label: 'Order reading', needs: 'admin.ops_read' },
      { page: '/numbers', label: 'Numbers', needs: 'admin.ops_read' },
    ],
  },
  {
    name: 'Admin',
    icon: 'team',
    pages: [
      { page: '/people', label: 'People', needs: 'admin.people_manage' },
      { page: '/audit', label: 'Audit log', needs: 'admin.audit_read' },
    ],
  },
];

/** What the first page says about each queue. */
export const QUEUES: Record<QueueKey, { page: string; label: string }> = {
  payments: { page: '/payments', label: 'Payments to check' },
  online_payments: { page: '/payments/online', label: 'Online payments to look at' },
  withdrawals: { page: '/withdrawals', label: 'Withdrawals to send' },
  held_payments: { page: '/market-money', label: 'Creator payments with no answer' },
  verification: { page: '/access-requests', label: 'Accounts to verify' },
  support: { page: '/support', label: 'New support cases' },
  feedback: { page: '/feedback', label: 'New feedback' },
  disputes: { page: '/disputes', label: 'Disputes to decide' },
  hire_disputes: { page: '/hire-disputes', label: 'Hire disputes to decide' },
  listings: { page: '/moderation', label: 'Listings to check' },
  briefs: { page: '/moderation', label: 'Hire briefs to check' },
  reviews: { page: '/moderation', label: 'Reviews reported' },
  today_cards: { page: '/moderation', label: 'Today cards to check' },
  intros: { page: '/moderation', label: 'Intro videos to check' },
  commissions: { page: '/commissions', label: 'Commissions on hold' },
  view_flags: { page: '/view-flags', label: 'View counts to check' },
  promotion_review: { page: '/promotions/review', label: 'Held discounts' },
  early_access: { page: '/early-access', label: 'Early-access requests' },
  couriers: { page: '/couriers', label: 'Couriers to connect again' },
  jobs: { page: '/jobs', label: 'Jobs that gave up' },
  webhooks: { page: '/jobs', label: 'Billing messages that broke' },
};

/** The groups a person sees: no page they may not open, no empty group. */
export function menuFor(can: (permission: string) => boolean): MenuGroup[] {
  return MENU.map((group) => ({ ...group, pages: group.pages.filter(({ needs }) => needs === null || can(needs)) })).filter(
    (group) => group.pages.length > 0,
  );
}

/** The page of the menu that `path` belongs to. The longest match wins, so "Held discounts" does
 * not also light up "Promotions". */
export function currentPage(path: string): string | null {
  const clean = path.replace(/\/+$/, '') || '/';
  return (
    MENU.flatMap((group) => group.pages.map(({ page }) => page))
      .filter((page) => clean === page || (page !== '/' && clean.startsWith(`${page}/`)))
      .sort((a, b) => b.length - a.length)[0] ?? null
  );
}

/** "3 h", "2 days": how long the oldest of a queue waits. */
export function age(since: string | null, now: number): string {
  if (!since) return '';
  const minutes = Math.max(0, Math.floor((now - Date.parse(since)) / 60_000));
  if (minutes < 60) return `${minutes} min`;
  if (minutes < 48 * 60) return `${Math.floor(minutes / 60)} h`;
  return `${Math.floor(minutes / 1440)} days`;
}
