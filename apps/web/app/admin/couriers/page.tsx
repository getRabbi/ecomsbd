'use client';

import { useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { HealthTable, type Health } from '@/components/admin/HealthTable';
import { Chip, List, Loaded, PageHead, Panel, ShopLink, words } from '@/components/admin/parts';
import { when } from '@/lib/admin-promos';

/** Shops whose courier account cannot book now, and how the courier services answer. */

type Account = {
  tenant_id: string;
  shop_name: string;
  provider: string;
  account_id: string;
  reason: string;
  since: string | null;
  last_refused_at: string | null;
  rechecked_at: string | null;
  book_again_allowed: boolean;
  masked_identifier: string | null;
};

const WHY: Record<string, [string, string]> = {
  NEEDS_RECONNECT: ['The courier refused the key', 'The seller must connect the account again in Settings.'],
  CREATE_NOT_PERMITTED: ['The courier does not let this account book', 'The seller must ask the courier to open booking by API, then press Check again.'],
};

export default function CouriersPage() {
  const { can } = useAdmin();
  const accounts = useAdminData<Account[]>('/courier-accounts');
  const health = useAdminData<Health[]>(can('admin.ops_read') ? '/ops/provider-health' : null);
  return (
    <>
      <PageHead title="Couriers" />
      <Panel title="Accounts that cannot book" hint="Only the seller can fix these. Call them if it takes long.">
        <Loaded from={accounts}>
          {(rows) => (
            <List
              rows={rows}
              rowKey={(row) => row.account_id}
              empty="None. Every connected courier works."
              testId="courier-accounts"
              columns={[
                { head: 'Shop', cell: (row) => <ShopLink id={row.tenant_id} name={row.shop_name} /> },
                {
                  head: 'Courier',
                  cell: (row) => (
                    <>
                      {words(row.provider)}
                      <div className="table__sub">{row.masked_identifier}</div>
                    </>
                  ),
                },
                {
                  head: 'What is wrong',
                  wide: true,
                  cell: (row) => (
                    <>
                      <strong>{WHY[row.reason]?.[0] ?? words(row.reason)}</strong>
                      <div className="table__sub">{WHY[row.reason]?.[1]}</div>
                    </>
                  ),
                },
                { head: 'Since', cell: (row) => when(row.since ?? row.last_refused_at) },
                { head: 'Seller checked again', cell: (row) => (row.rechecked_at ? when(row.rechecked_at) : <Chip tone="warn">Not yet</Chip>) },
              ]}
            />
          )}
        </Loaded>
      </Panel>
      {can('admin.ops_read') ? (
        <Panel title="How the services answer" hint="Couriers and every other service we call.">
          <Loaded from={health}>{(rows) => <HealthTable rows={rows} onDone={health.reload} />}</Loaded>
        </Panel>
      ) : null}
    </>
  );
}
