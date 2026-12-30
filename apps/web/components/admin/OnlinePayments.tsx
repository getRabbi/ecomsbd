'use client';

import { useEffect, useRef, useState } from 'react';

import { Field, Problem, problem, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { Chip, Facts, List, Loaded, Pager, Panel, ShopLink, usePages, words, type Tone } from '@/components/admin/parts';
import { ReasonAction } from '@/components/admin/ReasonAction';
import {
  ONLINE_PURPOSES,
  ONLINE_STATES,
  eventText,
  methodName,
  onlineActions,
  reasonText,
  refundEffect,
  refundWill,
  type OnlineDay,
  type OnlineRowState,
  type StaffOnlineDetail,
  type StaffOnlinePayment,
} from '@/lib/admin-online';
import { taka, takaToPaisa, when } from '@/lib/admin-promos';

/**
 * Payments made on the EPS page. What waits for a person stands first. Nothing here sends or
 * takes money: a refund is made by hand in EPS's own dashboard and only written down here.
 */

const TONE: Record<OnlineRowState, Tone> = { REVIEW: 'warn', PENDING: 'neutral', CREATED: 'neutral', PAID: 'good', EXPIRED: 'neutral', REFUNDED: 'neutral' };

function StateChip({ row }: { row: StaffOnlinePayment }) {
  return (
    <>
      <Chip tone={row.closed_at ? 'neutral' : TONE[row.state]}>{ONLINE_STATES[row.state]}</Chip>
      {row.closed_at ? <div className="table__sub">closed</div> : null}
      {row.refund_requested_at && !row.refunded_at ? <div className="table__sub">refund asked for</div> : null}
    </>
  );
}

export function OnlinePayments({ shop, onChanged }: { shop?: string; onChanged?: () => void }) {
  const [state, setState] = useState<'' | OnlineRowState>('');
  const [purpose, setPurpose] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [open, setOpen] = useState<string | null>(null);
  const query = new URLSearchParams(Object.entries({ state, purpose, from, to, tenant_id: shop ?? '' }).filter(([, value]) => value)).toString();
  const list = usePages<StaffOnlinePayment>(`/online-payments${query ? `?${query}` : ''}`);
  const changed = () => {
    list.reload();
    onChanged?.();
  };
  return (
    <>
      <Panel title="Online payments (EPS)" hint="Payments made on the EPS page. EPS's own answer decides; coming back from its page proves nothing.">
        <div className="admin__row">
          <Field label="State">
            <select className="input" value={state} onChange={(event) => setState(event.target.value as typeof state)} data-testid="online-state">
              {Object.entries(ONLINE_STATES).map(([code, name]) => (
                <option key={code} value={code}>
                  {name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Paid for">
            <select className="input" value={purpose} onChange={(event) => setPurpose(event.target.value)} data-testid="online-purpose">
              {Object.entries(ONLINE_PURPOSES).map(([code, name]) => (
                <option key={code} value={code}>
                  {name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Started from">
            <input className="input" type="date" value={from} max={to || undefined} onChange={(event) => setFrom(event.target.value)} />
          </Field>
          <Field label="to">
            <input className="input" type="date" value={to} min={from || undefined} onChange={(event) => setTo(event.target.value)} />
          </Field>
        </div>
        <Loaded from={list}>
          {(rows) => (
            <List
              rows={rows}
              rowKey={(row) => row.id}
              empty="No online payment here."
              testId="online-payments"
              columns={[
                { head: 'State', cell: (row) => <StateChip row={row} /> },
                ...(shop ? [] : [{ head: 'Shop', wide: true, cell: (row: StaffOnlinePayment) => <ShopLink id={row.tenant_id} name={row.shop_name} /> }]),
                {
                  head: 'Paid for',
                  wide: true,
                  cell: (row) => (
                    <>
                      {row.item}
                      {row.state === 'REVIEW' ? <div className="table__sub">{reasonText(row.reason)}</div> : null}
                    </>
                  ),
                },
                { head: 'Amount', num: true, cell: (row) => <strong>{taka(row.amount_paisa)}</strong> },
                { head: 'Our number', cell: (row) => <span className="admin__wrap">{row.merchant_txn_id}</span> },
                { head: 'Started', cell: (row) => when(row.created_at) },
                {
                  head: '',
                  cell: (row) => (
                    <button type="button" className="btn btn--sm" aria-expanded={open === row.id} onClick={() => setOpen(open === row.id ? null : row.id)} data-testid="online-open">
                      {open === row.id ? 'Hide' : 'Open'}
                    </button>
                  ),
                },
              ]}
            />
          )}
        </Loaded>
        <Pager {...list} />
      </Panel>
      {open ? <OnePayment key={open} id={open} onChanged={changed} /> : null}
    </>
  );
}

/** Said once already, above. */
const SHOWN = new Set(['merchant_txn_id', 'environment', 'eps_txn_id', 'financial_entity', 'other_payment', 'other_submission']);

/** The plain values EPS's answer left; nothing nested. */
function facts(record: Record<string, unknown> | null): [string, string][] {
  return Object.entries(record ?? {})
    .filter(([name, value]) => !SHOWN.has(name) && ['string', 'number', 'boolean'].includes(typeof value))
    .map(([name, value]) => {
      if (name.endsWith('_paisa') && typeof value === 'number') return [words(name.slice(0, -6)), taka(value)];
      return [words(name), name.endsWith('_at') ? when(String(value)) : String(value)];
    });
}

function OnePayment({ id, onChanged }: { id: string; onChanged: () => void }) {
  const admin = useAdmin();
  const detail = useAdminData<StaffOnlineDetail>(`/online-payments/${id}`);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);
  // Below a long list on a phone: the opened payment is brought into view, once.
  useEffect(() => box.current?.focus(), []);
  const canAct = admin.can('admin.billing_grant');

  const act = async (verb: string, body: Record<string, unknown> = {}) => {
    setSaid(null);
    const answer = await admin.call<{ asked?: boolean }>(`/online-payments/${id}/${verb}`, { method: 'POST', body });
    detail.reload();
    onChanged();
    admin.refreshHome?.();
    return answer;
  };
  async function check() {
    setBusy(true);
    setFailed(null);
    try {
      const { asked } = await act('check');
      setSaid(asked ? 'EPS was asked. The state above is what its answer proves.' : 'EPS was not asked: another check runs right now, or this payment has nothing left to ask.');
    } catch (caught) {
      setFailed(problem(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div ref={box} tabIndex={-1}>
    <Loaded from={detail}>
      {({ payment: row, other_claim, timeline }) => {
        const actions = onlineActions(row);
        return (
          <Panel title={`${row.item}, ${taka(row.amount_paisa)}`} testId="online-one">
            <p>
              <StateChip row={row} />
            </p>
            {reasonText(row.reason) ? <p>{reasonText(row.reason)}</p> : null}
            <Facts
              items={[
                ['Shop', row.shop_name],
                ['Our number', row.merchant_txn_id],
                ['EPS transaction', row.eps_txn_id ?? (row.evidence?.eps_txn_id as string | null | undefined)],
                ['Paid with', row.financial_entity ?? (row.evidence?.financial_entity as string | null | undefined)],
                ['EPS system', row.environment],
                ['Started', when(row.created_at)],
                ['Money confirmed', row.paid_at ? when(row.paid_at) : null],
                ['Checks', row.checks ? `${row.checks}, last ${when(row.last_checked_at)}` : 'none yet'],
                ['Last answer', row.last_result ? words(row.last_result) : null],
                ['Next check', row.next_check_at ? when(row.next_check_at) : null],
                ['Refund asked for', row.refund_requested_at ? when(row.refund_requested_at) : null],
                ['Refunded', row.refunded_at ? `${when(row.refunded_at)}, by ${row.refunded_by ?? '—'}` : null],
                ['Refund reference', row.refund_reference],
                ['Refund note', row.refund_note],
                ...facts(row.evidence).map(([name, value]): [string, string] => [`EPS said: ${name}`, value]),
                ['The other payment', row.evidence?.other_payment as string | null | undefined],
                ['What the refund did', refundEffect(row.refund_result)],
              ]}
            />
            {other_claim ? (
              <p className="admin__effect" data-testid="online-other-claim">
                The same invoice also has {methodName(other_claim.method)} {other_claim.trx_id} ({words(other_claim.state)}). Only one of the two may pay it.
              </p>
            ) : null}
            {canAct ? (
              <div className="admin__row">
                {actions.includes('check') ? (
                  <button type="button" className="btn btn--sm btn--primary" disabled={busy} onClick={() => void check()} data-testid="online-check">
                    {row.recoverable ? 'Check again and deliver' : 'Check again'}
                  </button>
                ) : null}
                {actions.includes('refund-requested') ? (
                  <ReasonAction
                    label="I asked for a refund"
                    testId="online-refund-asked"
                    reasonLabel="Why, 3 letters or more (audited)"
                    least={3}
                    warn="This only writes it down. Ask for the refund in the EPS dashboard first; the purchase stays until it is done."
                    run={(note) => act('refund-requested', { note })}
                  />
                ) : null}
                {actions.includes('close') ? (
                  <ReasonAction
                    label="Close: no money"
                    testId="online-close"
                    reasonLabel="What the EPS dashboard shows (audited)"
                    least={3}
                    tick="I looked in the EPS dashboard and this payment has no money"
                    run={(note) => act('close', { note })}
                  />
                ) : null}
              </div>
            ) : (
              <span className="card__hint">Only a super admin decides.</span>
            )}
            {said ? <p role="status">{said}</p> : null}
            <Problem text={failed} />
            {canAct && actions.includes('refunded') && row.refundable_paisa !== null ? (
              <Refunded due={row.refundable_paisa} will={refundWill(row)} run={(body) => act('refunded', body)} />
            ) : null}
            <h3>What happened</h3>
            <ul className="linklist" data-testid="online-timeline">
              {timeline.map((entry, at) => (
                <li key={at}>
                  {when(entry.at)} · {eventText(entry.event)}
                  {entry.by ? ` · ${entry.by}` : ''}
                  {entry.note ? <div className="table__sub">{/^[A-Z_]+$/.test(entry.note) ? reasonText(entry.note) : entry.note}</div> : null}
                </li>
              ))}
            </ul>
          </Panel>
        );
      }}
    </Loaded>
    </div>
  );
}

/** Writing down a refund that EPS shows as done. The whole amount, nothing less. */
function Refunded({ due, will, run }: { due: number; will: string; run: (body: Record<string, unknown>) => Promise<unknown> }) {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ reference: '', amount: '', reason: '' });
  const [seen, setSeen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const same = takaToPaisa(form.amount) === due;
  const ready = seen && same && form.reference.trim().length >= 4 && form.reason.trim().length >= 3;

  async function save() {
    setBusy(true);
    setFailed(null);
    try {
      await run({ reference: form.reference.trim(), amount_paisa: due, reason: form.reason.trim(), confirmed: true });
      setOpen(false);
    } catch (caught) {
      setFailed(problem(caught));
    } finally {
      setBusy(false);
    }
  }
  if (!open) {
    return (
      <p>
        <button type="button" className="btn btn--sm" onClick={() => setOpen(true)} data-testid="online-refund">
          Mark refunded
        </button>
      </p>
    );
  }
  return (
    <div className="admin__ask">
      <p className="admin__effect">
        This sends no money. First make the full refund in the EPS dashboard and wait until it shows there as done. Then write it down here. {will} The seller sees it in the payment history; tell them yourself.
      </p>
      <Field label="EPS's refund reference">
        <input className="input" autoComplete="off" maxLength={80} value={form.reference} onChange={(event) => setForm({ ...form, reference: event.target.value })} data-testid="online-refund-reference" />
      </Field>
      <Field label="Amount refunded, in taka" hint={`The whole payment: ${taka(due)}`}>
        <input className="input" inputMode="decimal" autoComplete="off" value={form.amount} aria-invalid={form.amount !== '' && !same} onChange={(event) => setForm({ ...form, amount: event.target.value })} data-testid="online-refund-amount" />
      </Field>
      <Field label="Why, 3 letters or more (audited)">
        <input className="input" autoComplete="off" maxLength={400} value={form.reason} onChange={(event) => setForm({ ...form, reason: event.target.value })} data-testid="online-refund-reason" />
      </Field>
      <label className="choice">
        <input type="checkbox" checked={seen} onChange={(event) => setSeen(event.target.checked)} data-testid="online-refund-seen" /> I see this refund as done in the EPS dashboard
      </label>
      <div className="admin__row">
        <button type="button" className="btn btn--primary btn--sm" disabled={busy || !ready} onClick={() => void save()} data-testid="online-refund-save">
          Mark refunded
        </button>
        <button type="button" className="btn btn--ghost btn--sm" disabled={busy} onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
      <Problem text={failed} />
    </div>
  );
}

/** Fourteen Bangladesh days unless others are asked for. */
export function OnlineDays() {
  const days = useAdminData<OnlineDay[]>('/online-payments/days');
  const cell = (count: number, paisa: number) => (count ? `${count} · ${taka(paisa)}` : '—');
  return (
    <Panel title="Per day" hint="Bangladesh days, before EPS's charges. A later refund counts on its own day and never lowers the day the money came. Compare with the EPS dashboard; it is not a settlement report.">
      <Loaded from={days}>
        {(rows) => (
          <List
            rows={rows}
            rowKey={(row) => row.day}
            empty="No day to show."
            testId="online-days"
            columns={[
              { head: 'Day', cell: (row) => row.day },
              { head: 'Paid', num: true, cell: (row) => cell(row.paid_count, row.paid_paisa) },
              { head: 'Refunded', num: true, cell: (row) => cell(row.refunded_count, row.refunded_paisa) },
              { head: 'Not settled yet', num: true, cell: (row) => cell(row.unresolved_count, row.unresolved_paisa) },
            ]}
          />
        )}
      </Loaded>
    </Panel>
  );
}
