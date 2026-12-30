'use client';

import { useState } from 'react';

import { useAdmin } from '@/components/admin/AdminConsole';
import { List, Loaded, Pager, Panel, ShopLink, Tabs, usePages } from '@/components/admin/parts';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { PLAN_NAMES, taka, when } from '@/lib/admin-promos';
import { methodName } from '@/lib/admin-online';

/**
 * TrxID payments: the ones waiting for a check first, oldest first. Approving gives the plan
 * or the pack at once, so it takes a tick that the money was found in the wallet; the seller
 * reads the reason of a rejection.
 */

type State = 'SUBMITTED' | 'APPROVED' | 'REJECTED';
type Payment = {
  id: string;
  tenant_id: string;
  shop_name: string | null;
  plan_code: string;
  purpose: 'PLAN' | 'CREDIT_PACK' | 'MARKET_FEE' | 'BALANCE';
  pack: { name_en?: string } | null;
  months: number;
  amount_paisa: number;
  method: string;
  payer_number_masked: string;
  trx_id: string;
  state: State;
  reviewed_by: string | null;
  reviewed_at: string | null;
  reason: string | null;
  created_at: string;
};

const TABS: Record<State, string> = { SUBMITTED: 'Waiting', APPROVED: 'Approved', REJECTED: 'Rejected' };

export function bought(row: Pick<Payment, 'purpose' | 'pack' | 'plan_code' | 'months'>): string {
  if (row.purpose === 'CREDIT_PACK') return row.pack?.name_en ?? 'Credit pack';
  if (row.purpose === 'MARKET_FEE') return 'Fee invoice';
  if (row.purpose === 'BALANCE') return 'Money for its balance';
  const name = (PLAN_NAMES as Record<string, string>)[row.plan_code] ?? row.plan_code;
  return `${name}, ${row.months === 12 ? '1 year' : `${row.months} month${row.months === 1 ? '' : 's'}`}`;
}

export function TrxPayments({ shop }: { shop?: string }) {
  const admin = useAdmin();
  const [state, setState] = useState<State>('SUBMITTED');
  const list = usePages<Payment>(`/payments?state=${state}${shop ? `&tenant_id=${shop}` : ''}`);
  const canDecide = admin.can('admin.billing_grant');

  const decide = async (row: Payment, verb: 'approve' | 'reject', body: Record<string, unknown>) => {
    await admin.call(`/payments/${row.id}/${verb}`, { method: 'POST', body });
    list.reload();
  };

  return (
    <Panel title="Payments by TrxID">
      <Tabs label="Payments to show" value={state} onChange={setState} tabs={TABS} testId="trx-tab" />
      <Loaded from={list}>
        {(rows) => (
          <List
            rows={rows}
            rowKey={(row) => row.id}
            empty={state === 'SUBMITTED' ? 'No payment is waiting.' : 'Nothing here yet.'}
            testId="trx-payments"
            columns={[
              ...(shop ? [] : [{ head: 'Shop', wide: true, cell: (row: Payment) => <ShopLink id={row.tenant_id} name={row.shop_name} /> }]),
              { head: 'Bought', cell: bought },
              { head: 'Amount', num: true, cell: (row) => <strong>{taka(row.amount_paisa)}</strong> },
              {
                head: 'TrxID',
                cell: (row) => (
                  <>
                    <strong>{row.trx_id}</strong>
                    <div className="table__sub">
                      {methodName(row.method)}
                      {row.method === 'EPS' || row.method === 'BALANCE' ? '' : ` from ${row.payer_number_masked}`}
                    </div>
                  </>
                ),
              },
              { head: 'Sent', cell: (row) => when(row.created_at) },
              {
                head: state === 'SUBMITTED' ? '' : 'Decision',
                wide: true,
                cell: (row) =>
                  state !== 'SUBMITTED' ? (
                    <>
                      {row.reviewed_by ?? '—'}, {when(row.reviewed_at)}
                      {row.reason ? <div className="table__sub">{row.reason}</div> : null}
                    </>
                  ) : canDecide ? (
                    <div className="admin__row">
                      <ReasonAction
                        label="Approve"
                        primary
                        testId="trx-approve"
                        reasonLabel="Note (optional)"
                        least={0}
                        warn={row.purpose === 'BALANCE' ? `${taka(row.amount_paisa)} goes into this shop's balance at once.` : `${bought(row)} starts for this shop at once.`}
                        tick={`I found this TrxID and ${taka(row.amount_paisa)} in our wallet`}
                        run={(note) => decide(row, 'approve', note ? { note } : {})}
                      />
                      <ReasonAction label="Reject" testId="trx-reject" reasonLabel="Reason (the seller reads it)" least={3} run={(reason) => decide(row, 'reject', { reason })} />
                    </div>
                  ) : (
                    <span className="card__hint">Only a super admin decides.</span>
                  ),
              },
            ]}
          />
        )}
      </Loaded>
      <Pager {...list} />
    </Panel>
  );
}
