'use client';

import { useEffect, useState } from 'react';

import { featureOpen } from './features';
import { useShop } from './shop';
import { useApi } from './useApi';

/** The numbers beside the menu (seller final, D3): what waits for the seller, never a total. */
export interface NavCounts {
  work: number;
  messages: number;
  payments: number;
}

/** `GET /market/seller/counts`; an API from before the seller final has no `work` and `payments`. */
export interface SellerCounts {
  requests: number;
  unread: number;
  /** Requests, samples, drafts to watch, offers that came back. */
  work?: number;
  /** Payments to creators the shop has not marked as sent. */
  payments?: number;
  /** Work's tabs: jobs that run, products on the market, what creators asked for. */
  jobs?: number;
  live?: number;
  asked?: number;
}

export function navCounts(counts: SellerCounts | null): NavCounts {
  return { work: counts?.work ?? counts?.requests ?? 0, messages: counts?.unread ?? 0, payments: counts?.payments ?? 0 };
}

/**
 * The menu's numbers for the seller's app. They wait until the page has had its turn: a
 * number beside the menu must never be the reason that the page itself comes later. A
 * screen that was open before shows the last ones at once (`last-answers`).
 */
export function useNavCounts(on: boolean): NavCounts {
  const { me, can } = useShop();
  const [turn, setTurn] = useState(false);
  useEffect(() => {
    if (!on) return undefined;
    const timer = window.setTimeout(() => setTurn(true), 1200);
    return () => window.clearTimeout(timer);
  }, [on]);
  const counts = useApi<SellerCounts>(on && turn && featureOpen(me, 'deals') && can('market.view') ? '/market/seller/counts' : null);
  return navCounts(counts.data);
}
