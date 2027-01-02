'use client';

import { useState } from 'react';

import HoverLink from '@/components/HoverLink';
import { Problem, problem, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { Both, type Names, type Sides } from '@/components/admin/market-parts';
import { Chip, List, Loaded, PageHead, Panel, ShopLink, Tabs, words } from '@/components/admin/parts';
import { taka, when } from '@/lib/admin-promos';

/** What shops owe creators, what shops owe us, and whether our books are right. */

type Statement = Sides & { id: string; amount_paisa: number; state: string; due_at: string | null; marked_at: string | null; period_end: string };
type Invoice = { id: string; tenant_id: string; month: string; amount_paisa: number; state: string; due_at: string | null; payment_submission_id: string | null };
type Recon = { rail: string; day: string; status: string; rail_total_paisa: number; ledger_total_paisa: number; mismatches: unknown };
type Check = { entries: number; accounts: number; unbalanced: string[]; empty: string[]; negative: { account_id: string; tenant_id: string; kind: string; balance_paisa: number }[]; ok: boolean };

const STATEMENTS = { OVERDUE: 'Late', HELD: 'No answer in 7 days', OPEN: 'To pay', PAID_MARKED: 'Shop says paid', DISPUTED: 'In a dispute', SETTLED: 'Paid' };
const INVOICES = { OPEN: 'To pay', SUBMITTED: 'TrxID sent', PAID: 'Paid' };

export default function MarketMoneyPage() {
  const { can } = useAdmin();
  return (
    <>
      <PageHead title="Statements and invoices" />
      <Statements />
      {can('admin.billing_read') ? <Invoices /> : null}
      <Books />
    </>
  );
}

function Statements() {
  const { href, can } = useAdmin();
  const [state, setState] = useState<keyof typeof STATEMENTS>('OVERDUE');
  const list = useAdminData<{ items: Statement[]; shops: Names }>(`/market/statements?state=${state}`);
  return (
    <Panel title="Shops to creators" hint="Commission a shop pays the creator itself.">
      <Tabs label="Which statements" value={state} onChange={setState} tabs={STATEMENTS} testId="statement-state" />
      <Loaded from={list}>
        {({ items, shops }) => (
          <List
            rows={items}
            rowKey={(row) => row.id}
            empty={state === 'OVERDUE' ? 'No shop is late.' : 'None.'}
            testId="statements"
            columns={[
              { head: 'Between', cell: (row) => <Both row={row} shops={shops} /> },
              { head: 'Amount', num: true, cell: (row) => <strong>{taka(row.amount_paisa)}</strong> },
              { head: 'For the time to', cell: (row) => when(row.period_end) },
              { head: 'Due', cell: (row) => when(row.due_at) },
              { head: 'Shop says paid', cell: (row) => when(row.marked_at) },
              {
                head: '',
                cell: (row) =>
                  can('admin.market_moderate') && ['OVERDUE', 'OPEN', 'PAID_MARKED'].includes(row.state) ? (
                    <HoverLink className="btn btn--ghost btn--sm" href={`${href('/disputes')}?statement_id=${row.id}`}>
                      Open a dispute
                    </HoverLink>
                  ) : null,
              },
            ]}
          />
        )}
      </Loaded>
    </Panel>
  );
}

function Invoices() {
  const { href } = useAdmin();
  const [state, setState] = useState<keyof typeof INVOICES>('OPEN');
  const list = useAdminData<{ items: Invoice[]; shops: Names }>(`/market/fee-invoices?state=${state}`);
  return (
    <Panel
      title="Shops to us"
      hint="The monthly fee for creator deals. A TrxID for it waits on the Payments page."
      actions={
        <HoverLink className="btn btn--ghost btn--sm" href={href('/payments')}>
          Payments
        </HoverLink>
      }
    >
      <Tabs label="Which invoices" value={state} onChange={setState} tabs={INVOICES} />
      <Loaded from={list}>
        {({ items, shops }) => (
          <List
            rows={items}
            rowKey={(row) => row.id}
            empty="None."
            testId="fee-invoices"
            columns={[
              { head: 'Shop', cell: (row) => <ShopLink id={row.tenant_id} name={shops[row.tenant_id]} /> },
              { head: 'Month', cell: (row) => row.month.slice(0, 7) },
              { head: 'Amount', num: true, cell: (row) => <strong>{taka(row.amount_paisa)}</strong> },
              { head: 'Due', cell: (row) => when(row.due_at) },
            ]}
          />
        )}
      </Loaded>
    </Panel>
  );
}

function Books() {
  const { call } = useAdmin();
  const runs = useAdminData<{ items: Recon[] }>('/market/recon-runs');
  const [check, setCheck] = useState<Check | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  function look() {
    setBusy(true);
    setFailed(null);
    call<Check>('/market/ledger/invariants', { method: 'POST' })
      .then(setCheck, (caught: unknown) => setFailed(problem(caught)))
      .finally(() => setBusy(false));
  }

  return (
    <Panel
      title="Are our books right?"
      hint="Every night the system checks this too. Looking changes nothing."
      actions={
        <button type="button" className="btn btn--sm" disabled={busy} onClick={look} data-testid="ledger-check">
          {busy ? 'Checking…' : 'Check now'}
        </button>
      }
    >
      <Problem text={failed} />
      {check ? (
        <div className={check.ok ? 'admin__done' : 'formerror'} role="status">
          {check.ok ? `All ${check.entries} entries in ${check.accounts} accounts are right.` : `Wrong: ${check.unbalanced.length} entries do not add up, ${check.empty.length} are empty, ${check.negative.length} accounts are below zero. Call a developer.`}
          {check.negative.map((row) => (
            <div key={row.account_id}>
              {words(row.kind)} {taka(row.balance_paisa)}: <ShopLink id={row.tenant_id} />
            </div>
          ))}
        </div>
      ) : null}
      <h3>The payment partner against our books, by day</h3>
      <Loaded from={runs}>
        {({ items }) => (
          <List
            rows={items}
            rowKey={(row) => `${row.rail}-${row.day}`}
            empty="No day was compared: no payment partner is on."
            testId="recon-runs"
            columns={[
              { head: 'Day', cell: (row) => row.day },
              { head: 'Partner', cell: (row) => words(row.rail) },
              { head: 'They say', num: true, cell: (row) => taka(row.rail_total_paisa) },
              { head: 'We say', num: true, cell: (row) => taka(row.ledger_total_paisa) },
              { head: 'Result', wide: true, cell: (row) => <Chip tone={row.rail_total_paisa === row.ledger_total_paisa ? 'good' : 'bad'}>{words(row.status)}</Chip> },
            ]}
          />
        )}
      </Loaded>
    </Panel>
  );
}
