'use client';

import { ShopLink, words } from '@/components/admin/parts';

/** Words and small parts the marketplace pages share. */

export type Names = Record<string, string>;
export type Sides = { seller_tenant_id: string; creator_tenant_id: string };

/** Both sides of a deal, open to their pages. */
export function Both({ row, shops }: { row: Sides; shops: Names }) {
  return (
    <>
      <ShopLink id={row.seller_tenant_id} name={shops[row.seller_tenant_id]} />
      <div>
        with <ShopLink id={row.creator_tenant_id} name={shops[row.creator_tenant_id]} />
      </div>
    </>
  );
}

export const DISPUTE_KIND: Record<string, string> = {
  ATTRIBUTION: 'Which creator brought the order',
  COMMISSION_AMOUNT: 'The amount of the commission',
  NON_PAYMENT: 'The shop has not paid',
  CONTENT_BREACH: 'The content broke the deal',
  FRAUD: 'Cheating',
  DELIVERABLE_QUALITY: 'The post is not as agreed',
  NOT_PUBLISHED: 'The post was not published',
  REMOVED_EARLY: 'The post was taken down early',
  METRICS: 'The view numbers',
};

export const SIDE: Record<string, string> = { SELLER: 'the shop', CREATOR: 'the creator', SUPPORT: 'staff', SYSTEM: 'the system' };

export const COMMISSION_STATE: Record<string, string> = {
  TRACKED: 'order just came in',
  PENDING: 'waiting for delivery',
  EARNED: 'earned, in the waiting time',
  RELEASABLE: 'ready to pay',
  RELEASED: 'released to the creator',
  STATEMENTED: 'on a statement',
  SETTLED: 'paid',
  PAID_OUT: 'paid out',
  VOID: 'cancelled',
};

export const inWords = (map: Record<string, string>, code: string): string => map[code] ?? words(code);
