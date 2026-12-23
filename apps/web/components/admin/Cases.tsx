'use client';

import { useRouter } from 'next/navigation';
import { useState, type FormEvent } from 'react';

import HoverLink from '@/components/HoverLink';
import { Field, Problem, problem, useAdmin } from '@/components/admin/AdminConsole';
import { Chip, List, Loaded, PageHead, Pager, Panel, ShopLink, ShopPicker, Tabs, usePages, words, type Tone } from '@/components/admin/parts';
import { when } from '@/lib/admin-promos';

/** Support cases: feedback from the apps, what the system asks a person to check, and what staff open. */

export type Severity = 'LOW' | 'NORMAL' | 'HIGH' | 'CRITICAL';
export type Case = {
  id: string;
  reference: string;
  tenant_id: string | null;
  shop_name: string | null;
  case_type: string;
  severity: Severity;
  status: string;
  subject: string;
  detail: string | null;
  assigned_to: string | null;
  resolution: string | null;
  created_at: string;
  resolved_at: string | null;
};

export const STATUS: Record<string, string> = {
  OPEN: 'New',
  INVESTIGATING: 'Being looked at',
  WAITING_ON_SELLER: 'Waiting for the seller',
  WAITING_ON_PROVIDER: 'Waiting for a provider',
  RESOLVED: 'Solved',
  CLOSED: 'Closed',
};
const TONE: Record<string, Tone> = { OPEN: 'warn', INVESTIGATING: 'warn', RESOLVED: 'good' };
export const SEVERITY: Record<Severity, string> = { LOW: 'Low', NORMAL: 'Normal', HIGH: 'High', CRITICAL: 'Very high' };
export const TYPES: Record<string, string> = {
  OTHER: 'Something else',
  BILLING: 'Plan or payment',
  PAYOUT: 'Payout',
  RECONCILIATION: 'Money difference',
  COURIER: 'Courier',
  ORDER: 'Order',
  DATA: 'Data',
  ACCOUNT: 'Account',
};

export function CaseState({ row }: { row: Pick<Case, 'status' | 'severity'> }) {
  return (
    <>
      <Chip tone={TONE[row.status]}>{STATUS[row.status] ?? words(row.status)}</Chip>{' '}
      {row.severity === 'HIGH' || row.severity === 'CRITICAL' ? <Chip tone="bad">{SEVERITY[row.severity]}</Chip> : null}
    </>
  );
}

export function CaseList({ path, empty, withShop = true }: { path: string; empty: string; withShop?: boolean }) {
  const { href } = useAdmin();
  const list = usePages<Case>(path);
  return (
    <>
      <Loaded from={list}>
        {(rows) => (
          <List
            rows={rows}
            rowKey={(row) => row.id}
            empty={empty}
            testId="support-cases"
            columns={[
              {
                head: 'What',
                wide: true,
                cell: (row) => (
                  <>
                    <HoverLink className="admin__shop" href={`${href('/support/one')}?id=${row.id}`} data-testid="case-open">
                      {row.subject}
                    </HoverLink>
                    {/* A feedback's title is its own first words. */}
                    {row.detail && !row.detail.replace(/\s+/g, ' ').startsWith(row.subject) ? <div>{row.detail.length > 160 ? `${row.detail.slice(0, 160)}…` : row.detail}</div> : null}
                    <div className="table__sub">
                      {row.reference} · {(TYPES[row.case_type] ?? words(row.case_type)).toLowerCase()}
                    </div>
                  </>
                ),
              },
              ...(withShop ? [{ head: 'Shop', cell: (row: Case) => <ShopLink id={row.tenant_id} name={row.shop_name} /> }] : []),
              { head: 'State', cell: (row) => <CaseState row={row} /> },
              { head: 'Who has it', cell: (row) => row.assigned_to ?? 'Nobody' },
              { head: 'Opened', cell: (row) => when(row.created_at) },
            ]}
          />
        )}
      </Loaded>
      <Pager {...list} />
    </>
  );
}

/** Staff open a case themselves, after a phone call for example. */
export function NewCase({ shop: given }: { shop?: { tenant_id: string; name: string } }) {
  const admin = useAdmin();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [shop, setShop] = useState<{ tenant_id: string; name: string } | null>(given ?? null);
  const [type, setType] = useState('OTHER');
  const [severity, setSeverity] = useState<Severity>('NORMAL');
  const [subject, setSubject] = useState('');
  const [detail, setDetail] = useState('');
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  async function make(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setFailed(null);
    try {
      const made = await admin.call<Case>('/support-cases', {
        method: 'POST',
        body: { subject: subject.trim(), detail: detail.trim() || null, case_type: type, severity, tenant_id: shop?.tenant_id ?? null },
      });
      router.push(`${admin.href('/support/one')}?id=${made.id}`);
    } catch (caught) {
      setFailed(problem(caught));
      setBusy(false);
    }
  }

  if (!open) {
    return (
      <div>
        <button type="button" className="btn" onClick={() => setOpen(true)} data-testid="case-new">
          Open a case
        </button>
      </div>
    );
  }
  return (
    <Panel title="Open a case" hint="The shop does not see it until you answer them.">
      <form onSubmit={(event) => void make(event)}>
        {given ? null : <ShopPicker label="About which shop or creator (optional)" value={shop} onChange={setShop} />}
        <div className="admin__fields admin__fields--2">
          <Field label="About">
            <select className="input" value={type} onChange={(event) => setType(event.target.value)}>
              {Object.entries(TYPES).map(([code, name]) => (
                <option key={code} value={code}>
                  {name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="How urgent">
            <select className="input" value={severity} onChange={(event) => setSeverity(event.target.value as Severity)}>
              {Object.entries(SEVERITY).map(([code, name]) => (
                <option key={code} value={code}>
                  {name}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <Field label="In a few words">
          <input className="input" required minLength={3} maxLength={200} value={subject} onChange={(event) => setSubject(event.target.value)} data-testid="case-subject" />
        </Field>
        <Field label="Details">
          <textarea className="input" rows={4} maxLength={4000} value={detail} onChange={(event) => setDetail(event.target.value)} />
        </Field>
        <div className="admin__row">
          <button type="submit" className="btn btn--primary" disabled={busy || subject.trim().length < 3} data-testid="case-make">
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

const SHOWN = { unsolved: 'Not solved', OPEN: STATUS.OPEN, WAITING_ON_SELLER: STATUS.WAITING_ON_SELLER, WAITING_ON_PROVIDER: STATUS.WAITING_ON_PROVIDER, RESOLVED: STATUS.RESOLVED, CLOSED: STATUS.CLOSED, '': 'All' };

/** The page of the cases, and the page of the feedback: the same list, split by who wrote it. */
export function CasePage({ title, hint, feedback }: { title: string; hint: string; feedback: boolean }) {
  const [status, setStatus] = useState<keyof typeof SHOWN>('unsolved');
  const filter = status === 'unsolved' ? '&unsolved=true' : status ? `&status=${status}` : '';
  return (
    <>
      <PageHead title={title} hint={hint} />
      {feedback ? null : <NewCase />}
      <Panel>
        <Tabs label="Which ones" value={status} onChange={setStatus} tabs={SHOWN} testId="case-status" />
        <CaseList path={`/support-cases?feedback=${feedback}${filter}`} empty={status === 'unsolved' ? 'Nothing waits.' : 'Nothing here.'} />
      </Panel>
    </>
  );
}
