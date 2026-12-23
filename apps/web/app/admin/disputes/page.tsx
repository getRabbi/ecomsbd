'use client';

import { useRouter, useSearchParams } from 'next/navigation';
import { useState, type FormEvent } from 'react';

import HoverLink from '@/components/HoverLink';
import { Field, Problem, problem, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { Both, DISPUTE_KIND, inWords, SIDE, type Names, type Sides } from '@/components/admin/market-parts';
import { List, Loaded, PageHead, Panel, Tabs } from '@/components/admin/parts';
import { when } from '@/lib/admin-promos';

/** Disputes about deals and commissions. The two sides talk first; staff decide what is left. */

type Row = Sides & { id: string; kind: string; state: string; opened_by_side: string; support_opened: boolean; summary: string; respond_by: string | null; escalated_at: string | null; resolved_at: string | null; created_at: string };

const STATES = { IN_MEDIATION: 'Waiting for us', OPEN: 'New', RESPONDED: 'Being talked about', RESOLVED: 'Decided', WITHDRAWN: 'Taken back' };

export default function DisputesPage() {
  const { href } = useAdmin();
  const [state, setState] = useState<keyof typeof STATES>('IN_MEDIATION');
  const list = useAdminData<{ items: Row[]; shops: Names }>(`/market/disputes?state=${state}`);
  return (
    <>
      <PageHead title="Disputes" hint="Between a shop and a creator, about a deal or its commission." />
      <Panel>
        <Tabs label="Which ones" value={state} onChange={setState} tabs={STATES} testId="dispute-state" />
        <Loaded from={list}>
          {({ items, shops }) => (
            <List
              rows={items}
              rowKey={(row) => row.id}
              empty={state === 'IN_MEDIATION' ? 'No dispute waits for us.' : 'None.'}
              testId="disputes"
              columns={[
                {
                  head: 'About',
                  wide: true,
                  cell: (row) => (
                    <>
                      <HoverLink className="admin__shop" href={`${href('/disputes/one')}?id=${row.id}`} data-testid="dispute-open">
                        {inWords(DISPUTE_KIND, row.kind)}
                      </HoverLink>
                      <div>{row.summary}</div>
                    </>
                  ),
                },
                { head: 'Between', cell: (row) => <Both row={row} shops={shops} /> },
                { head: 'Opened by', cell: (row) => `${inWords(SIDE, row.opened_by_side)}${row.support_opened ? ', through us' : ''}` },
                {
                  head: state === 'IN_MEDIATION' ? 'With us since' : state === 'OPEN' ? 'Answer due' : 'Opened',
                  cell: (row) => when(state === 'IN_MEDIATION' ? (row.escalated_at ?? row.created_at) : state === 'OPEN' ? row.respond_by : row.created_at),
                },
              ]}
            />
          )}
        </Loaded>
      </Panel>
      <OpenOne />
    </>
  );
}

const ABOUT = { commission_id: 'A commission', statement_id: 'A statement', contract_id: 'A deal' } as const;

/** For a person who called us, or who is over their own limit of open disputes. */
function OpenOne() {
  const admin = useAdmin();
  const router = useRouter();
  const given = useSearchParams();
  const linked = (Object.keys(ABOUT) as (keyof typeof ABOUT)[]).find((key) => given.get(key));
  const [open, setOpen] = useState(linked !== undefined);
  const [about, setAbout] = useState<keyof typeof ABOUT>(linked ?? 'commission_id');
  const [target, setTarget] = useState(linked ? (given.get(linked) ?? '') : '');
  const [side, setSide] = useState('SELLER');
  const [kind, setKind] = useState(linked === 'statement_id' ? 'NON_PAYMENT' : 'COMMISSION_AMOUNT');
  const [summary, setSummary] = useState('');
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const kinds = about === 'commission_id' ? ['COMMISSION_AMOUNT', 'ATTRIBUTION', 'FRAUD'] : about === 'statement_id' ? ['NON_PAYMENT'] : ['CONTENT_BREACH', 'FRAUD'];
  const chosen = kinds.includes(kind) ? kind : kinds[0];

  async function make(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setFailed(null);
    try {
      const made = await admin.call<{ id: string }>('/market/disputes', { method: 'POST', body: { side, kind: chosen, summary: summary.trim(), [about]: target.trim() } });
      router.push(`${admin.href('/disputes/one')}?id=${made.id}`);
    } catch (caught) {
      setFailed(problem(caught));
      setBusy(false);
    }
  }

  if (!open) {
    return (
      <div>
        <button type="button" className="btn" onClick={() => setOpen(true)} data-testid="dispute-new">
          Open a dispute for someone
        </button>
      </div>
    );
  }
  return (
    <Panel title="Open a dispute for someone" hint="Both sides are told. The money it is about stops until it is decided.">
      <form onSubmit={(event) => void make(event)}>
        <div className="admin__fields">
          <Field label="For">
            <select className="input" value={side} onChange={(event) => setSide(event.target.value)}>
              <option value="SELLER">The shop</option>
              <option value="CREATOR">The creator</option>
            </select>
          </Field>
          <Field label="About">
            <select className="input" value={about} onChange={(event) => setAbout(event.target.value as keyof typeof ABOUT)}>
              {Object.entries(ABOUT).map(([key, name]) => (
                <option key={key} value={key}>
                  {name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="What is wrong">
            <select className="input" value={chosen} onChange={(event) => setKind(event.target.value)}>
              {kinds.map((code) => (
                <option key={code} value={code}>
                  {DISPUTE_KIND[code]}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <Field label={`Its id (${about === 'commission_id' ? 'from Held commissions' : about === 'statement_id' ? 'from Statements and invoices' : 'from the address of the deal page'})`}>
          <input className="input" autoComplete="off" value={target} onChange={(event) => setTarget(event.target.value)} />
        </Field>
        <Field label="What they say (the other side reads it)">
          <textarea className="input" rows={3} maxLength={1000} value={summary} onChange={(event) => setSummary(event.target.value)} />
        </Field>
        <div className="admin__row">
          <button type="submit" className="btn btn--primary" disabled={busy || summary.trim().length < 3 || !/^[0-9a-f-]{36}$/i.test(target.trim())}>
            Open it
          </button>
          <button type="button" className="btn btn--ghost" onClick={() => setOpen(false)}>
            Cancel
          </button>
        </div>
        <Problem text={failed} />
      </form>
    </Panel>
  );
}
