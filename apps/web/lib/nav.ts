import type { IconName } from '../components/icons';
import type { StringKey } from './i18n';
import type { WorkspaceKind } from './me';
import { navPath } from './personas.ts';

/**
 * The menus of the three apps, and the Workstation's tools.
 *
 * `permission` names the permission the destination's own list endpoint
 * requires, so a destination is hidden only when the API would refuse it
 * anyway. That is display policy — the API still authorizes every request,
 * and a hidden route reached by URL renders its own permission error.
 */

export interface NavItem {
  href: string;
  labelKey: StringKey;
  icon: IconName;
  permission?: string;
  /** Seller final (D3): the number that stands beside it: what waits for the seller. */
  count?: 'work' | 'messages' | 'payments' | 'orders' | 'chats';
}

export interface NavGroup {
  labelKey: StringKey;
  items: NavItem[];
  /** The menu shows the items only; the palette and a screen reader still say the name. */
  bare?: boolean;
}

/** Seller final (D21): the Workstation, exactly nine items. Everything else is on `/dashboard/tools` (`TOOLS`). */
export const NAV: NavGroup[] = [
  {
    labelKey: 'shell.workstation',
    bare: true,
    items: [
      { href: '/dashboard', labelKey: 'nav.g.today', icon: 'home' },
      { href: '/orders', labelKey: 'nav.orders', icon: 'orders', permission: 'order.view', count: 'orders' },
      { href: '/inbox', labelKey: 'nav.buyerMessages', icon: 'messaging', permission: 'order.write', count: 'chats' },
      { href: '/products', labelKey: 'nav.products', icon: 'products', permission: 'product.view' },
      { href: '/couriers', labelKey: 'nav.couriers', icon: 'couriers' },
      { href: '/customers', labelKey: 'nav.customers', icon: 'customers', permission: 'customer.view' },
      { href: '/money', labelKey: 'nav.moneyGroup', icon: 'money', permission: 'money.view' },
      { href: '/insights', labelKey: 'nav.reports', icon: 'insights', permission: 'order.view' },
      { href: '/dashboard/tools', labelKey: 'nav.moreTools', icon: 'apps' },
    ],
  },
];

/** The Workstation's other tools, by what they are for. No tool was removed, only its menu line (D21). */
export const TOOLS: NavGroup[] = [
  {
    labelKey: 'nav.t.orders',
    items: [
      { href: '/returns', labelKey: 'nav.returns', icon: 'returns', permission: 'order.view' },
      { href: '/network', labelKey: 'nav.riskCheck', icon: 'network', permission: 'order.view' },
      { href: '/automation', labelKey: 'nav.automation', icon: 'automation', permission: 'order.view' },
      { href: '/imports', labelKey: 'nav.imports', icon: 'imports', permission: 'order.view' },
      { href: '/integrations', labelKey: 'nav.connections', icon: 'connections', permission: 'order.view' },
      { href: '/order-sources', labelKey: 'nav.sources', icon: 'sources', permission: 'order.view' },
    ],
  },
  {
    labelKey: 'nav.t.stock',
    items: [
      { href: '/procurement', labelKey: 'nav.procurement', icon: 'procurement', permission: 'product.view' },
      { href: '/forecasting', labelKey: 'nav.forecasting', icon: 'forecasting', permission: 'product.view' },
      { href: '/campaigns', labelKey: 'nav.campaigns', icon: 'campaigns', permission: 'customer.view' },
      { href: '/messaging', labelKey: 'nav.messaging', icon: 'messaging', permission: 'customer.view' },
    ],
  },
  {
    labelKey: 'nav.moneyGroup',
    items: [
      { href: '/reconciliation', labelKey: 'nav.reconciliation', icon: 'reconcile', permission: 'money.view' },
      { href: '/money/receivables', labelKey: 'nav.receivables', icon: 'document', permission: 'money.view' },
      { href: '/money/payouts', labelKey: 'nav.payouts', icon: 'money', permission: 'money.view' },
      { href: '/expenses', labelKey: 'nav.expenses', icon: 'document', permission: 'money.view' },
    ],
  },
  {
    labelKey: 'nav.t.how',
    items: [
      { href: '/settings/delivery', labelKey: 'nav.deliveryRules', icon: 'couriers', permission: 'settings.manage' },
      { href: '/settings/features', labelKey: 'nav.features', icon: 'connections', permission: 'order.cancel' },
      { href: '/settings/autopilot', labelKey: 'nav.autopilot', icon: 'automation', permission: 'settings.manage' },
      { href: '/settings/voice', labelKey: 'nav.callVoice', icon: 'bell', permission: 'settings.manage' },
      { href: '/settings/sms', labelKey: 'nav.sms', icon: 'messaging', permission: 'order.cancel' },
      { href: '/settings/risk-provider', labelKey: 'nav.riskProvider', icon: 'network' },
      { href: '/settings/extension', labelKey: 'nav.extension', icon: 'connections', permission: 'settings.manage' },
      { href: '/developers', labelKey: 'nav.developers', icon: 'developers', permission: 'settings.manage' },
    ],
  },
];

/** Pages under "More tools": the menu lights that line, and the page's way back leads there. */
export function isTool(pathname: string): boolean {
  return pathname.startsWith('/settings/') || TOOLS.some((group) => group.items.some((item) => !item.href.startsWith('/money') && isActive(pathname, item.href)));
}

/** The three apps of the network-first program; each has its own shell. */
export type AppName = 'network' | 'workstation' | 'studio';

/**
 * Seller final (D1): the seller's app, exactly nine items. (Today) Home · Analytics,
 * (Creators) Find creators · Work · Messages, (Orders and money) Orders · Payments,
 * (Shop) Shop page · Settings; the shell puts the Workstation's button under them. What
 * had an item of its own before is a part of one of these (`old-routes.mjs`).
 * The entries name no permission: a screen whose actions need approval says so in
 * place, never a missing menu, and the API authorizes every request anyway.
 */
export const NETWORK_NAV: NavGroup[] = [
  {
    labelKey: 'nav.g.today',
    items: [
      { href: '/home', labelKey: 'nav.home', icon: 'home' },
      { href: '/analytics', labelKey: 'an.title', icon: 'insights' },
    ],
  },
  {
    labelKey: 'nav.g.creators',
    items: [
      { href: '/creators/explore', labelKey: 'nav.findCreators', icon: 'search' },
      { href: '/creators/work', labelKey: 'nav.work', icon: 'briefcase', count: 'work' },
      { href: '/creators/inbox', labelKey: 'nav.messages', icon: 'messaging', count: 'messages' },
    ],
  },
  {
    labelKey: 'nav.g.ordersMoney',
    items: [
      { href: '/creators/orders', labelKey: 'nav.orders', icon: 'products' },
      { href: '/creators/money', labelKey: 'nav.payments', icon: 'wallet', count: 'payments' },
    ],
  },
  {
    labelKey: 'nav.g.shop',
    items: [
      { href: '/creators/shop-profile', labelKey: 'nav.shopPage', icon: 'store' },
      { href: '/creators/account', labelKey: 'nav.settings', icon: 'settings' },
    ],
  },
];

/**
 * D5: the Creator Studio, exactly Home · Opportunities · Brands · My work · Messages ·
 * Earnings · Profile · Settings. The shop's screens call seller-only APIs, which
 * refuse a Studio.
 */
export const STUDIO_NAV: NavGroup[] = [
  {
    labelKey: 'nav.g.discover',
    items: [
      { href: '/studio', labelKey: 'nav.home', icon: 'home' },
      { href: '/studio/opportunities', labelKey: 'nav.opportunities', icon: 'compass' },
      { href: '/studio/brands', labelKey: 'nav.brands', icon: 'store' },
    ],
  },
  {
    labelKey: 'nav.g.workspace',
    items: [
      { href: '/studio/work', labelKey: 'nav.myWork', icon: 'briefcase' },
      { href: '/studio/inbox', labelKey: 'nav.messages', icon: 'messaging' },
      { href: '/studio/earnings', labelKey: 'nav.earnings', icon: 'wallet' },
    ],
  },
  {
    labelKey: 'nav.g.account',
    items: [
      { href: '/studio/profile', labelKey: 'nav.profile', icon: 'user' },
      { href: '/studio/settings', labelKey: 'nav.settings', icon: 'settings' },
    ],
  },
];

/** The menu of one app. */
export function navFor(app: AppName): NavGroup[] {
  if (app === 'studio') return STUDIO_NAV;
  if (app === 'network') return NETWORK_NAV;
  return NAV;
}

/** Where a workspace lands (D1): the network for a seller, the Studio for a creator. */
export function homeHref(kind: WorkspaceKind): string {
  return kind === 'CREATOR' ? '/studio' : '/home';
}

/**
 * Shortcuts offered by the command palette. Each lands on the screen where the
 * action already lives — the palette is a faster way in, not a second form.
 * Each entry opens a destination that exists — the composer, the paste
 * detector, the product and expense forms, the risk check.
 */
export interface QuickAction {
  id: string;
  href: string;
  labelKey: StringKey;
  icon: IconName;
  permission?: string;
}

export const QUICK_ACTIONS: QuickAction[] = [
  { id: 'new-order', href: '/orders?new=1', labelKey: 'act.newOrder', icon: 'plus', permission: 'order.write' },
  { id: 'paste-order', href: '/orders?paste=1', labelKey: 'act.pasteOrder', icon: 'inbox', permission: 'order.write' },
  { id: 'book', href: '/orders?status=CONFIRMED', labelKey: 'act.bookCourier', icon: 'couriers', permission: 'order.book' },
  { id: 'add-product', href: '/products?new=1', labelKey: 'act.addProduct', icon: 'products', permission: 'product.write' },
  { id: 'stock', href: '/products', labelKey: 'act.stock', icon: 'products', permission: 'inventory.adjust' },
  { id: 'expense', href: '/expenses?new=1', labelKey: 'act.addExpense', icon: 'money', permission: 'money.reconcile' },
  { id: 'risk', href: '/network?check=1', labelKey: 'act.riskCheck', icon: 'network', permission: 'customer.risk_view' },
  { id: 'import', href: '/imports', labelKey: 'act.import', icon: 'imports', permission: 'order.view' },
  { id: 'reconcile', href: '/reconciliation', labelKey: 'act.reconcile', icon: 'reconcile', permission: 'money.reconcile' },
  { id: 'notifications', href: '/notifications', labelKey: 'act.notifications', icon: 'bell' },
  { id: 'shop', href: '/creators/account?s=orders', labelKey: 'act.shopSettings', icon: 'store', permission: 'settings.manage' },
];

/** Items this member may use. `null` permissions — not known yet — allow all. */
export function allowed<T extends { permission?: string }>(
  items: T[],
  permissions: ReadonlySet<string> | null,
): T[] {
  if (permissions === null) {
    return items;
  }
  return items.filter((item) => item.permission === undefined || permissions.has(item.permission));
}

/**
 * The groups this member can use, with empty groups dropped.
 *
 * `null` permissions — still loading, or `/me` failed — show everything rather
 * than nothing: a sidebar that empties while a request is in flight is worse
 * than one link that answers with a permission error.
 */
export function visibleNav(
  groups: NavGroup[],
  permissions: ReadonlySet<string> | null,
): NavGroup[] {
  return groups
    .map((group) => ({ ...group, items: allowed(group.items, permissions) }))
    .filter((group) => group.items.length > 0);
}

export function isActive(pathname: string, href: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}

/**
 * The one destination to highlight: the longest href that contains the path,
 * so `/money/payouts` lights Payouts and not Money overview as well.
 */
export function activeHref(pathname: string, hrefs: string[]): string | null {
  let best: string | null = null;
  for (const href of hrefs) {
    if (isActive(pathname, href) && (best === null || href.length > best.length)) {
      best = href;
    }
  }
  return best;
}

/**
 * A post-sign-in destination, only if it is a path on this site.
 *
 * `next` arrives in the address bar, so anyone can write it: `//evil.example`
 * and `/\evil.example` are both read by browsers as another host. Only a plain
 * absolute path is accepted, and never the sign-in page itself.
 */
export function safeNextPath(value: string | null | undefined): string | null {
  if (!value || !value.startsWith('/') || value.startsWith('//') || value.startsWith('/\\')) {
    return null;
  }
  if (/[\u0000-\u001f]/.test(value) || value.includes('://')) {
    return null;
  }
  if (value === '/sign-in' || value.startsWith('/sign-in?') || value.startsWith('/sign-in/')) {
    return null;
  }
  return value;
}

/** The menu's name for a path ("Payments"), for "Log in to go back to …"; null for a first page. */
export function pageName(path: string): StringKey | null {
  const pathname = navPath(path.split(/[?#]/)[0]!);
  const items = [...NETWORK_NAV, ...STUDIO_NAV, ...NAV].flatMap((group) => group.items);
  const href = activeHref(pathname, items.map((item) => item.href));
  return href === null || ['/home', '/studio', '/dashboard'].includes(href) ? null : items.find((item) => item.href === href)!.labelKey;
}

/** The section a path belongs to — where a shop switch should land. */
export function sectionOf(pathname: string): string {
  const first = pathname.split('/').filter(Boolean)[0];
  return first ? `/${first}` : '/dashboard';
}
