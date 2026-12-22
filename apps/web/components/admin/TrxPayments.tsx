'use client';

import { useState } from 'react';

import { Problem, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { LogoLoader } from '@/components/Loader';
import { PLAN_NAMES, taka, when } from '@/lib/admin-promos';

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
  purpose: 'PLAN' | 'CREDIT_PACK' | 'MARKET_FEE';
  pack: { name_en?: string } | null;
  months: number;
  amount_paisa: number;
  method: 'BKASH' | 'NAGAD';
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
  const name = (PLAN_NAMES as Record<string, string>)[row.plan_code] ?? row.plan_code;
  return `${name}, ${row.months === 12 ? '1 year' : `${row.months} month${row.months === 1 ? '' : 's'}`}`;
}

export function TrxPayments() {
  const admin = useAdmin();
  const [state, setState] = useState<State>('SUBMITTED');
  const { data, error, reload } = useAdminData<Payment[]>(`/payments?state=${state}&limit=100`);
  const canDecide = admin.can('admin.billing_grant');

  const decide = async (row: Payment, verb: 'approve' | 'reject', body: Record<string, unknown>) => {
    await admin.call(`/payments/${row.id}/${verb}`, { method: 'POST', body });
    reload();
  };

  return (
    <section className="card card__body">
      <h2>Payments by TrxID</h2>
      <div className="admin__row" role="radiogroup" aria-label="Payments to show">
        {(Object.keys(TABS) as State[]).map((code) => (
          <label className="choice" key={code}>
            <input type="radio" name="payment-state" checked={state === code} onChange={() => setState(code)} data-testid={`trx-tab-${code}`} /> {TABS[code]}
          </label>
        ))}
      </div>
      {!data ? (
        error ? <Problem text={error} /> : <LogoLoader label="Loading…" />
      ) : data.length === 0 ? (
        <p className="card__hint">{state === 'SUBMITTED' ? 'No payment is waiting.' : 'Nothing here yet.'}</p>
      ) : (
        <div className="tablewrap">
          <table className="table" data-testid="trx-payments">
            <thead>
              <tr>
                <th>Shop</th>
                <th>Bought</th>
                <th>Amount</th>
                <th>TrxID</th>
                <th>Sent</th>
                <th>{state === 'SUBMITTED' ? '' : 'Decision'}</th>
              </tr>
            </thead>
            <tbody>
              {data.map((row) => (
                <tr key={row.id}>
                  <td className="admin__wrap">
                    {row.shop_name ?? '—'}
                    <div className="table__sub">{row.tenant_id}</div>
                  </td>
                  <td>{bought(row)}</td>
                  <td>{taka(row.amount_paisa)}</td>
                  <td>
                    <strong>{row.trx_id}</strong>
                    <div className="table__sub">
                      {row.method === 'NAGAD' ? 'Nagad' : 'bKash'} from {row.payer_number_masked}
                    </div>
                  </td>
                  <td>{when(row.created_at)}</td>
                  <td className="admin__wrap">
                    {state !== 'SUBMITTED' ? (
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
                          tick={`I found this TrxID and ${taka(row.amount_paisa)} in our wallet`}
                          run={(note) => decide(row, 'approve', note ? { note } : {})}
                        />
                        <ReasonAction label="Reject" testId="trx-reject" reasonLabel="Reason (the seller reads it)" least={3} run={(reason) => decide(row, 'reject', { reason })} />
                      </div>
                    ) : (
                      <span className="card__hint">Only a super admin decides.</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
