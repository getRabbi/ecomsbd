'use client';

import { useState } from 'react';

import { Field, save, useAdminData } from '@/components/admin/AdminConsole';
import { List, Loaded, Panel, ShopLink } from '@/components/admin/parts';
import { percent, taka, toCsv, toDhakaInput } from '@/lib/admin-promos';

/** Confirmation calls per shop and day: how many were answered, how many confirmed, the cost. */

type Row = {
  tenant_id: string;
  shop_name: string;
  day: string;
  calls: number;
  answered: number;
  confirmed: number;
  answer_rate_bps: number;
  confirm_rate_bps: number;
  cost_paisa: number | null;
  cost_estimated: boolean;
  calls_without_cost: number;
  providers: string[];
};

const COLUMNS = ['day', 'shop_name', 'tenant_id', 'calls', 'answered', 'confirmed', 'cost_paisa', 'cost_estimated', 'calls_without_cost'];
const rate = (bps: number) => percent(Math.round(bps / 10) * 10);

export function CallReport({ shop }: { shop?: string }) {
  const [days, setDays] = useState('7');
  const [today] = useState(() => Date.now());
  const day = (ago: number) => toDhakaInput(new Date(today - ago * 86_400_000).toISOString()).slice(0, 10);
  const report = useAdminData<{ rows: Row[] }>(`/voice/report?from=${day(Number(days) - 1)}&to=${day(0)}${shop ? `&tenant_id=${shop}` : ''}`);
  return (
    <Panel
      title="Calls"
      actions={
        <button type="button" className="btn btn--ghost btn--sm" disabled={!report.data?.rows.length} onClick={() => save('calls.csv', toCsv((report.data?.rows ?? []) as unknown as Record<string, unknown>[], COLUMNS))}>
          Export (CSV)
        </button>
      }
    >
      <div className="admin__row">
        <Field label="Show">
          <select className="input" value={days} onChange={(event) => setDays(event.target.value)}>
            <option value="1">Today</option>
            <option value="7">7 days</option>
            <option value="31">31 days</option>
          </select>
        </Field>
      </div>
      <Loaded from={report}>
        {({ rows }) => (
          <List
            rows={rows}
            rowKey={(row) => `${row.day}-${row.tenant_id}`}
            empty="No call in these days."
            testId="call-report"
            columns={[
              { head: 'Day', cell: (row) => row.day },
              ...(shop ? [] : [{ head: 'Shop', cell: (row: Row) => <ShopLink id={row.tenant_id} name={row.shop_name} /> }]),
              { head: 'Calls', num: true, cell: (row) => row.calls },
              { head: 'Answered', num: true, cell: (row) => `${row.answered} (${rate(row.answer_rate_bps)})` },
              { head: 'Confirmed', num: true, cell: (row) => `${row.confirmed} (${rate(row.confirm_rate_bps)})` },
              {
                head: 'Cost',
                num: true,
                cell: (row) => (
                  <>
                    {taka(row.cost_paisa)}
                    {row.cost_estimated ? <div className="table__sub">estimate</div> : null}
                    {row.calls_without_cost ? <div className="table__sub">{row.calls_without_cost} calls with no known cost</div> : null}
                  </>
                ),
              },
            ]}
          />
        )}
      </Loaded>
    </Panel>
  );
}
