'use client';

import { useState } from 'react';

import { Field, useAdmin } from '@/components/admin/AdminConsole';
import { Chip, List, Loaded, PageHead, Pager, Panel, ShopLink, StateChip, Tabs, usePages, words, type Shop } from '@/components/admin/parts';
import { PLAN_NAMES, when } from '@/lib/admin-promos';

/** Every shop and creator, newest first, with a search and filters. */

type Row = Shop & { business_category: string; created_at: string; subscription_status: string; order_count: number };

export default function ShopsPage() {
  const { can } = useAdmin();
  const [text, setText] = useState('');
  const [asked, setAsked] = useState('');
  const [kind, setKind] = useState<'SELLER' | 'CREATOR' | 'ALL'>('SELLER');
  const [status, setStatus] = useState('');
  const [test, setTest] = useState('false');
  const query = new URLSearchParams({ q: asked, kind });
  if (status) query.set('status', status);
  if (test) query.set('test', test);
  const list = usePages<Row>(`/tenants?${query}`);
  return (
    <>
      <PageHead title="Shops" hint={can('admin.tenant_block') ? 'Open a shop to see its plan, payments and cases, or to block it.' : 'Open a shop to see its plan, payments and cases.'} />
      <Panel>
        <Tabs label="Kind" value={kind} onChange={setKind} tabs={{ SELLER: 'Shops', CREATOR: 'Creators', ALL: 'Both' }} testId="shops-kind" />
        <form
          className="admin__row"
          onSubmit={(event) => {
            event.preventDefault();
            setAsked(text.trim());
          }}
        >
          <Field label="Name, id, last 4 digits of the owner's number, or a whole e-mail">
            <input className="input" type="search" autoComplete="off" value={text} onChange={(event) => setText(event.target.value)} style={{ minWidth: 320 }} data-testid="shops-find" />
          </Field>
          <Field label="State">
            <select className="input" value={status} onChange={(event) => setStatus(event.target.value)} data-testid="shops-status">
              <option value="">Any</option>
              <option value="ACTIVE">Open</option>
              <option value="SUSPENDED">Blocked</option>
              <option value="PENDING_DELETION">Asked to be deleted</option>
            </select>
          </Field>
          <Field label="Accounts">
            <select className="input" value={test} onChange={(event) => setTest(event.target.value)}>
              <option value="false">Real</option>
              <option value="true">Test</option>
              <option value="">Both</option>
            </select>
          </Field>
          <button type="submit" className="btn btn--primary">
            Search
          </button>
        </form>
        <Loaded from={list}>
          {(rows) => (
            <List
              rows={rows}
              testId="shops"
              rowKey={(row) => row.tenant_id}
              empty={asked ? 'Nothing found. An e-mail address must be whole.' : 'No shop here.'}
              columns={[
                {
                  head: 'Name',
                  wide: true,
                  cell: (row) => (
                    <ShopLink
                      id={row.tenant_id}
                      name={row.name}
                      sub={
                        <>
                          {row.kind === 'CREATOR' ? 'creator' : words(row.business_category)} {row.is_test ? <Chip tone="warn">Test</Chip> : null}
                        </>
                      }
                    />
                  ),
                },
                { head: 'State', cell: (row) => <StateChip status={row.status} /> },
                { head: 'Plan', cell: (row) => (PLAN_NAMES as Record<string, string>)[row.plan] ?? row.plan },
                { head: 'Orders', num: true, cell: (row) => row.order_count.toLocaleString('en-US') },
                { head: "Owner's number", cell: (row) => row.owner_masked_phone ?? '—' },
                { head: 'Joined', cell: (row) => when(row.created_at) },
              ]}
            />
          )}
        </Loaded>
        <Pager {...list} />
      </Panel>
    </>
  );
}
