'use client';

import { useEffect, useState } from 'react';

import { api } from './api';
import { dealReviewHref, workNoticeHref } from './market-trust';
import { subscribeToRevalidation } from './revalidate';
import { useSession } from './session';

/**
 * The notification centre's shared pieces: the wire shape, where an alert's
 * target lives on the desktop, and the sidebar's unread badge.
 */

/** Fired after anything that changes the unread count; the sidebar badge listens. */
export const NOTIFICATIONS_CHANGED = 'ecomsbd:notifications-changed';

export const NOTIFICATION_CATEGORIES = [
  'MONEY',
  'RECONCILIATION',
  'COURIER',
  'RETURNS',
  'INVENTORY',
  'IMPORTS',
  'CRM',
  'ORDERS',
  // V5: deals, deal chat (shown only where the API lists it for the member).
  'MARKET',
] as const;

export interface AppNotification {
  id: string;
  kind: string;
  severity: 'INFO' | 'ACTION' | 'WARNING' | 'CRITICAL';
  category: string;
  state: 'NEW' | 'READ' | 'RESOLVED';
  /** Already worded by the API in the requested language. */
  title: string;
  body: string;
  amount_paisa: number;
  read_at: string | null;
  resolved_at: string | null;
  payload: { target?: { route?: string; id?: string; action?: string; event?: string; contract_id?: string } };
  created_at: string;
}

/**
 * U3: staff's verification decision. Home's VerificationCard is the one place
 * that says whether the account is verified, so an old "Your account is
 * verified" notice is not repeated in the activity list beside it.
 */
export function isVerificationNotice(notification: Pick<AppNotification, 'payload'>): boolean {
  return notification.payload?.target?.route === 'network_access';
}

/** Activity rows for a Home: deal news only, newest `limit`. */
export function activityItems(items: AppNotification[] | undefined, limit = 5): AppNotification[] {
  return (items ?? []).filter((item) => !isVerificationNotice(item)).slice(0, limit);
}

export interface NotificationPreferences {
  muted_categories: string[];
  /** The categories this member's role receives, decided by the API. */
  categories: string[];
}

/**
 * Where an alert's target lives on the desktop.
 *
 * The API names a screen, not a URL. Targets are mapped to the list screen that
 * holds them; a target this build does not know opens nothing rather than
 * guessing, because landing on the wrong page is worse than staying put.
 */
const WEB_ROUTES: Record<string, string> = {
  // Plans (Q3): low SMS / calls and plan reminders open the workstation page.
  billing: '/creators/plan#plans',
  customers: '/customers?segment=FOLLOW_UP_DUE',
  receivables: '/money/receivables',
  payouts: '/money/payouts',
  payout: '/money/payouts',
  expenses: '/expenses',
  chat_orders: '/inbox',
  reconciliation: '/reconciliation',
  reconciliation_case: '/reconciliation',
  returns: '/returns',
  import: '/imports',
  imports: '/imports',
  courier_account: '/couriers',
  courier_accounts: '/couriers',
  order: '/orders',
  orders: '/orders',
  product: '/products',
  products: '/products',
  profit: '/dashboard',
  purchase_order: '/procurement',
  purchase_orders: '/procurement',
  payables: '/procurement/payables',
  forecasting: '/forecasting',
  // V5 Phase M2: the API names the side (seller section or creator Studio).
  market_seller: '/creators/work?tab=products&show=creators',
  market_studio: '/studio/deals',
  // V5 Phase M5: a new matching deal, the morning digest → the Studio feed.
  market_studio_feed: '/studio',
  market_seller_inbox: '/creators/inbox',
  market_studio_inbox: '/studio/inbox',
  // V5 WP-M6.1: a level up → the Studio's level page.
  market_studio_level: '/studio/level',
  // V6 WP-H2.3: hires and campaigns, per side; a social connection that ran out.
  hire: '/creators/work?tab=jobs',
  hire_seller: '/creators/work?tab=jobs',
  hire_studio: '/studio/hires',
  hire_campaign: '/creators/work?tab=jobs&show=briefs',
  hire_opportunity: '/studio/opportunities',
  hire_channels: '/studio/channels',
  // R2 F3: the rest of the network's targets (app/market/notify.py).
  market_studio_earnings: '/studio/earnings',
  market_seller_money: '/creators/money',
  market_seller_disputes: '/creators/money?tab=disputes',
  market_studio_disputes: '/studio/disputes',
};

/**
 * R2 F3 (R5): a notice opens inside the app it is shown in. Targets that name no
 * side, or that would leave the Network for the Workstation, are mapped here.
 */
const APP_ROUTES: Record<NotificationApp, Record<string, string>> = {
  network: { network_access: '/home', hire: '/creators/work?tab=jobs', order: '/creators/orders', orders: '/creators/orders' },
  studio: { network_access: '/studio', hire: '/studio/hires' },
  workstation: {},
};

/** Targets whose id opens one record rather than the list. */
const RECORD_ROUTES: Record<string, (id: string) => string> = {
  order: (id) => `/orders?order=${encodeURIComponent(id)}`,
  product: (id) => `/products?product=${encodeURIComponent(id)}`,
  customer: (id) => `/customers/${encodeURIComponent(id)}`,
  purchase_order: (id) => `/procurement/${encodeURIComponent(id)}`,
  hire_seller: (id) => `/creators/hires/${encodeURIComponent(id)}`,
  hire_studio: (id) => `/studio/hires/${encodeURIComponent(id)}`,
  hire_campaign: (id) => `/creators/campaigns/${encodeURIComponent(id)}`,
  hire_opportunity: (id) => `/studio/opportunities/${encodeURIComponent(id)}`,
};

export function hrefFor(notification: Pick<AppNotification, 'payload'>, app?: NotificationApp): string | null {
  const route = notification.payload?.target?.route;
  // The low-balance notification's button: straight to the packs.
  if (route === 'billing' && notification.payload?.target?.action === 'top_up') return '/creators/plan#top-up';
  const id = notification.payload?.target?.id;
  const review = route ? dealReviewHref(WEB_ROUTES[route], notification.payload?.target) : null;
  if (review) return review;
  const work = route === 'market_studio' ? workNoticeHref(notification.payload?.target?.event) : null;
  if (work) return work;
  const inApp = route && app ? APP_ROUTES[app][route] : undefined;
  if (inApp) {
    return inApp;
  }
  if (route && id && RECORD_ROUTES[route]) {
    return RECORD_ROUTES[route](id);
  }
  return route ? (WEB_ROUTES[route] ?? null) : null;
}

/** R2 F3: the slowest the bell polls when no realtime message arrives. */
export const BELL_POLL_MS = 60_000;

/** R2 R4: which app's notices the API counts and lists (`?app=`). */
export type NotificationApp = 'network' | 'studio' | 'workstation';

/**
 * The unread count of one app's notices for the bell and the sidebar badge:
 * loaded on navigation, at once on a realtime "notifications" message or a
 * resync, after anything that changes it here, and otherwise at most every
 * {@link BELL_POLL_MS} while the tab is visible.
 */
export function useUnreadCount(pathname: string, app: NotificationApp): number {
  const [count, setCount] = useState(0);
  const { session } = useSession();

  useEffect(() => {
    if (!session) return;
    let cancelled = false;
    const load = () =>
      api
        .get<{ unread: number }>('/notifications/unread-count', { app })
        .then((body) => {
          if (!cancelled) setCount(body.unread);
        })
        .catch(() => {
          // A badge that cannot load stays as it was; the page itself reports errors.
        });
    load();
    window.addEventListener(NOTIFICATIONS_CHANGED, load);
    const stopLive = subscribeToRevalidation((request) => {
      if (request.topics ? request.topics.has('notifications') : request.fresh) load();
    });
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') load();
    }, BELL_POLL_MS);
    return () => {
      cancelled = true;
      window.removeEventListener(NOTIFICATIONS_CHANGED, load);
      stopLive();
      window.clearInterval(timer);
    };
  }, [session, pathname, app]);

  return count;
}
