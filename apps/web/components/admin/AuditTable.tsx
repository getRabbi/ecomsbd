'use client';

import { List, Loaded, Pager, ShopLink, usePages, words } from '@/components/admin/parts';
import { when } from '@/lib/admin-promos';

/** The audit log: who did what, when, and why. Nothing here can be changed. */

type Entry = {
  id: string;
  action: string;
  actor_type: string;
  actor_label: string | null;
  entity_type: string;
  entity_id: string | null;
  reason: string | null;
  context: Record<string, unknown> | null;
  admin: string | null;
  tenant_id: string | null;
  shop_name: string | null;
  created_at: string;
};

/** The small facts of an entry in one line: `status: RESOLVED, months: 1`. */
function facts(context: Entry['context']): string {
  return Object.entries(context ?? {})
    .filter(([key, value]) => key !== 'admin' && value !== null && value !== '')
    .map(([key, value]) => `${key.replace(/_/g, ' ')}: ${typeof value === 'object' ? JSON.stringify(value) : String(value)}`)
    .join(', ');
}

export function AuditTable({ path, withShop = true }: { path: string; withShop?: boolean }) {
  const list = usePages<Entry>(path);
  return (
    <>
      <Loaded from={list}>
        {(rows) => (
          <List
            rows={rows}
            rowKey={(row) => row.id}
            empty="Nothing here."
            testId="audit"
            columns={[
              { head: 'When', cell: (row) => when(row.created_at) },
              { head: 'Who', cell: (row) => row.admin ?? row.actor_label ?? words(row.actor_type) },
              {
                head: 'What',
                wide: true,
                cell: (row) => (
                  <>
                    <strong>{row.action.replace(/^admin\./, '').replace(/[._]/g, ' ')}</strong>
                    {row.reason ? <div>{row.reason}</div> : null}
                    <div className="table__sub">{facts(row.context)}</div>
                  </>
                ),
              },
              ...(withShop ? [{ head: 'Shop', wide: true, cell: (row: Entry) => (row.tenant_id ? <ShopLink id={row.tenant_id} name={row.shop_name} /> : '—') }] : []),
            ]}
          />
        )}
      </Loaded>
      <Pager {...list} />
    </>
  );
}
