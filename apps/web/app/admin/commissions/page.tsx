'use client';

import HoverLink from '@/components/HoverLink';
import { useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { Both, COMMISSION_STATE, inWords, type Names, type Sides } from '@/components/admin/market-parts';
import { Chip, List, Loaded, PageHead, Panel } from '@/components/admin/parts';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { taka, when } from '@/lib/admin-promos';

/** Commissions the checks for cheating stopped, the most doubtful first. */

type Row = Sides & { id: string; order_id: string; attribution_id: string; state: string; reason: string | null; review_score: number; commission_paisa: number; created_at: string };

const WHY: Record<string, string> = {
  SELF_PURCHASE: 'The buyer looks like the creator or their family',
  CUSTOMER_BURST: 'Many orders from the same people in a short time',
  RETURN_ANOMALY: 'Far more returns than usual with this creator',
};

export default function CommissionsPage() {
  const admin = useAdmin();
  const list = useAdminData<{ items: Row[]; shops: Names }>('/market/integrity');
  return (
    <>
      <PageHead title="Held commissions" hint="The checks for cheating stopped these. The creator is not paid until you decide." />
      <Panel>
        <Loaded from={list}>
          {({ items, shops }) => (
            <List
              rows={items}
              rowKey={(row) => row.id}
              empty="No commission is held."
              testId="commissions"
              columns={[
                {
                  head: 'Why',
                  wide: true,
                  cell: (row) => (
                    <>
                      <strong>{inWords(WHY, row.reason ?? 'unknown')}</strong>
                      <div className="table__sub">
                        order {row.order_id.slice(0, 8)}…, {inWords(COMMISSION_STATE, row.state)}
                      </div>
                    </>
                  ),
                },
                { head: 'How doubtful', cell: (row) => <Chip tone={row.review_score >= 0.7 ? 'bad' : row.review_score >= 0.4 ? 'warn' : 'neutral'}>{Math.round(row.review_score * 100)} of 100</Chip> },
                { head: 'Between', cell: (row) => <Both row={row} shops={shops} /> },
                { head: 'Commission', num: true, cell: (row) => <strong>{taka(row.commission_paisa)}</strong> },
                { head: 'Since', cell: (row) => when(row.created_at) },
                {
                  head: '',
                  cell: (row) => {
                    const decide = (decision: 'CLEAR' | 'VOID') => async (note: string) => {
                      await admin.call(`/market/commissions/${row.id}/integrity`, { method: 'POST', body: { decision, note } });
                      list.reload();
                    };
                    return (
                      <div className="admin__row">
                        <ReasonAction label="It is fine" warn={`${taka(row.commission_paisa)} goes on its normal way to the creator.`} testId="commission-clear" run={decide('CLEAR')} />
                        <ReasonAction label="Cancel it" warn={`The creator does not get ${taka(row.commission_paisa)}. If it was already paid, it is taken back from what comes next. This cannot be undone.`} testId="commission-void" run={decide('VOID')} />
                        <ReasonAction
                          label="Not this creator's order"
                          warn="The order no longer counts for this creator, and the commission is cancelled with it. This cannot be undone."
                          testId="attribution-revoke"
                          run={async (note) => {
                            await admin.call(`/market/attributions/${row.attribution_id}/revoke`, { method: 'POST', body: { reason: 'SUPPORT_REVOKED', note } });
                            list.reload();
                          }}
                        />
                        <HoverLink className="btn btn--ghost btn--sm" href={`${admin.href('/disputes')}?commission_id=${row.id}`}>
                          Open a dispute
                        </HoverLink>
                      </div>
                    );
                  },
                },
              ]}
            />
          )}
        </Loaded>
      </Panel>
    </>
  );
}
