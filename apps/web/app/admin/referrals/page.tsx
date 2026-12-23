'use client';

import { useState } from 'react';

import { useAdminData } from '@/components/admin/AdminConsole';
import { Chip, List, Loaded, PageHead, Panel, ShopLink, Tabs, words } from '@/components/admin/parts';
import { when } from '@/lib/admin-promos';

/** Shops that invited shops, and what each of the two got. */

type Row = {
  id: string;
  tenant_id: string;
  referred_tenant_id: string;
  shop_name: string | null;
  referred_shop_name: string | null;
  state: 'PENDING' | 'REWARDED' | 'VOID';
  void_reason: string | null;
  referred_credit_state: string;
  referrer_credit_state: string;
  referrer_hold_reason: string | null;
  rewarded_at: string | null;
  created_at: string;
};

const SHOWN = { all: ['All', ''], waiting: ['Waiting', '&state=PENDING'], done: ['Rewarded', '&state=REWARDED'], held: ['No reward for the inviter', '&referrer_credit=HELD'], void: ['Refused', '&state=VOID'] } as const;
const WHY: Record<string, string> = {
  LINKED: 'the same people run both shops',
  NOT_FIRST_PAYMENT: 'the new shop had paid before',
  SHOP_NOT_ACTIVE: 'the inviting shop was not open',
  PROVIDER_SUBSCRIPTION: 'the inviting shop pays through a store',
};

export default function ReferralsPage() {
  const [shown, setShown] = useState<keyof typeof SHOWN>('all');
  const list = useAdminData<Row[]>(`/referrals?limit=200${SHOWN[shown][1]}`);
  return (
    <>
      <PageHead title="Referrals" hint="A shop invites another. Both get a reward after the new shop's first settled creator deal." />
      <Panel>
        <Tabs label="Which ones" value={shown} onChange={setShown} tabs={{ all: SHOWN.all[0], waiting: SHOWN.waiting[0], done: SHOWN.done[0], held: SHOWN.held[0], void: SHOWN.void[0] }} />
        <Loaded from={list}>
          {(rows) => (
            <>
              <List
                rows={rows}
                rowKey={(row) => row.id}
                empty="None."
                testId="referrals"
                columns={[
                  { head: 'Invited by', cell: (row) => <ShopLink id={row.tenant_id} name={row.shop_name} /> },
                  { head: 'New shop', cell: (row) => <ShopLink id={row.referred_tenant_id} name={row.referred_shop_name} /> },
                  {
                    head: 'State',
                    wide: true,
                    cell: (row) => (
                      <>
                        <Chip tone={row.state === 'REWARDED' ? 'good' : row.state === 'VOID' ? 'bad' : 'warn'}>{row.state === 'REWARDED' ? 'Rewarded' : row.state === 'VOID' ? 'Refused' : 'Waiting for the first deal'}</Chip>
                        {row.void_reason ? <div className="table__sub">{WHY[row.void_reason] ?? words(row.void_reason)}</div> : null}
                      </>
                    ),
                  },
                  {
                    head: 'Reward',
                    wide: true,
                    cell: (row) => (
                      <>
                        inviter {words(row.referrer_credit_state)}, new shop {words(row.referred_credit_state)}
                        {row.referrer_hold_reason ? <div className="table__sub">{WHY[row.referrer_hold_reason] ?? words(row.referrer_hold_reason)}</div> : null}
                      </>
                    ),
                  },
                  { head: 'Joined', cell: (row) => when(row.created_at) },
                ]}
              />
              {rows.length === 200 ? <p className="card__hint">The newest 200 are shown.</p> : null}
            </>
          )}
        </Loaded>
      </Panel>
    </>
  );
}
