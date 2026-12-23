'use client';

import { useState } from 'react';

import { useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { Both, inWords, type Names, type Sides } from '@/components/admin/market-parts';
import { Chip, List, Loaded, PageHead, Panel, Tabs } from '@/components/admin/parts';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { percent, when } from '@/lib/admin-promos';

/** Posts of hires whose view numbers look bought or wrong. */

type Row = Sides & { id: string; hire_id: string; code: string; state: string; details: Record<string, unknown> | null; raised_at: string; decided_at: string | null; note: string | null };

const CODE: Record<string, string> = {
  VIEW_SPIKE: 'The views jumped much faster than normal',
  ENGAGEMENT_ANOMALY: 'Likes and comments do not fit the views',
  REGION_MISMATCH: 'The viewers are not where the shop asked for',
  RECHECK_DROP: 'Views went down after they were counted',
};
const STATES = { OPEN: 'To check', UPHELD: 'Wrong', CLEARED: 'Fine' };

export default function ViewFlagsPage() {
  const admin = useAdmin();
  const [state, setState] = useState<keyof typeof STATES>('OPEN');
  const list = useAdminData<{ items: Row[]; shops: Names }>(`/hire-metrics/flags?state=${state}`);
  return (
    <>
      <PageHead title="View counts to check" hint="Look at the post itself before you decide." />
      <Panel>
        <Tabs label="Which ones" value={state} onChange={setState} tabs={STATES} />
        <Loaded from={list}>
          {({ items, shops }) => (
            <List
              rows={items}
              rowKey={(row) => row.id}
              empty="None."
              testId="view-flags"
              columns={[
                {
                  head: 'What',
                  wide: true,
                  cell: (row) => (
                    <>
                      <strong>{inWords(CODE, row.code)}</strong>
                      <div className="table__sub">
                        {Object.entries(row.details ?? {})
                          .map(([key, value]) => `${key.replace(/_bps$/, '').replace(/_/g, ' ')}: ${key.endsWith('_bps') ? percent(Number(value)) : typeof value === 'object' ? JSON.stringify(value) : String(value)}`)
                          .join(', ')}
                      </div>
                      {row.note ? <div>{row.note}</div> : null}
                    </>
                  ),
                },
                { head: 'Between', cell: (row) => <Both row={row} shops={shops} /> },
                { head: 'Found', cell: (row) => when(row.raised_at) },
                {
                  head: '',
                  cell: (row) => {
                    if (row.state !== 'OPEN') return <Chip tone={row.state === 'UPHELD' ? 'bad' : 'good'}>{row.state === 'UPHELD' ? 'Wrong' : 'Fine'}</Chip>;
                    const decide = (upheld: boolean) => async (note: string) => {
                      await admin.call(`/hire-metrics/flags/${row.id}/decide`, { method: 'POST', body: { upheld, note } });
                      list.reload();
                    };
                    return (
                      <div className="admin__row">
                        <ReasonAction
                          label="It is fine"
                          least={3}
                          warn={row.code === 'VIEW_SPIKE' ? 'The money kept back longer because of it goes on its normal way.' : 'It is closed. No money moves.'}
                          testId="flag-clear"
                          run={decide(false)}
                        />
                        <ReasonAction label="It is wrong" least={3} warn="It is noted as wrong and the money stays kept back. No money moves by itself: the shop can open a dispute, and you decide that." testId="flag-uphold" run={decide(true)} />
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
