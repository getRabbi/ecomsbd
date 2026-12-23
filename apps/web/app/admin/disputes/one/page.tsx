'use client';

import { useSearchParams } from 'next/navigation';
import { useState } from 'react';

import { Field, Problem, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { Both, COMMISSION_STATE, DISPUTE_KIND, inWords, SIDE, type Names, type Sides } from '@/components/admin/market-parts';
import { Chip, Facts, Loaded, PageHead, Panel, words } from '@/components/admin/parts';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { taka, takaToPaisa, when } from '@/lib/admin-promos';

/** One dispute: what each side said, the money it is about, and the decision. */

type Event = { kind: string; actor_side: string; body: string | null; images: string[]; created_at: string };
type Dispute = Sides & {
  id: string;
  kind: string;
  state: string;
  outcome: string | null;
  opened_by_side: 'SELLER' | 'CREATOR';
  hire_id: string | null;
  attribution_id: string | null;
  contract_id: string | null;
  summary: string;
  respond_by: string | null;
  resolved_at: string | null;
  resolution_note: string | null;
  adjustment_direction: string | null;
  adjustment_paisa: number;
  created_at: string;
  commission: { state: string; commission_paisa: number; order_id: string } | null;
  statement: { state: string; amount_paisa: number; due_at: string | null } | null;
  shops: Names;
  events: Event[];
};

const OUTCOME = { UPHELD: 'The complaint is right', PARTIAL: 'Partly right', REJECTED: 'The complaint is not right' } as const;
const EVENT: Record<string, string> = { OPENED: 'opened it', RESPONSE: 'answered', EVIDENCE: 'sent proof', ESCALATED: 'asked us to decide', NOTE: 'wrote', RESOLVED: 'decided', WITHDRAWN: 'took it back' };

export default function DisputePage() {
  const id = useSearchParams().get('id') ?? '';
  const known = /^[0-9a-f-]{36}$/i.test(id);
  const found = useAdminData<Dispute>(known ? `/market/disputes/${id}` : null);
  if (!known) return <Problem text="This link names no dispute." />;
  return (
    <Loaded from={found}>
      {(row) => {
        const over = row.state === 'RESOLVED' || row.state === 'WITHDRAWN';
        return (
          <>
            <PageHead title={inWords(DISPUTE_KIND, row.kind)} hint={`Opened ${when(row.created_at)} by ${inWords(SIDE, row.opened_by_side)}`}>
              <Chip tone={over ? 'neutral' : 'warn'}>{over ? (row.state === 'RESOLVED' ? 'Decided' : 'Taken back') : 'Open'}</Chip>
            </PageHead>
            <div className="admin__split">
              <div className="admin__stack">
                <Panel title="What they say">
                  <p className="admin__text">{row.summary}</p>
                  <ul className="admin__talk">
                    {row.events.map((event, at) => (
                      <li key={at}>
                        <p className="table__sub">
                          {inWords(SIDE, event.actor_side)} {inWords(EVENT, event.kind)} · {when(event.created_at)}
                        </p>
                        {event.body ? <p className="admin__text">{event.body}</p> : null}
                        <Pictures urls={event.images} />
                      </li>
                    ))}
                  </ul>
                </Panel>
                {over ? null : row.hire_id ? <Problem text="This one is about a hire. Decide it on the Hire disputes page." /> : <Decide row={row} onDone={found.reload} />}
              </div>
              <Panel title="About it">
                <Facts
                  items={[
                    ['Between', <Both key="both" row={row} shops={row.shops} />],
                    ['Commission', row.commission ? `${taka(row.commission.commission_paisa)}, ${inWords(COMMISSION_STATE, row.commission.state)}` : null],
                    ['Statement', row.statement ? `${taka(row.statement.amount_paisa)}, ${words(row.statement.state)}, due ${when(row.statement.due_at)}` : null],
                    ['Answer due', row.state === 'OPEN' ? when(row.respond_by) : null],
                    ['Decision', row.outcome ? inWords(OUTCOME, row.outcome) : null],
                    ['Money moved', row.adjustment_paisa ? `${taka(row.adjustment_paisa)} ${row.adjustment_direction === 'CREDIT_CREATOR' ? 'to the creator' : 'back from the creator'}` : null],
                    ['Why', row.resolution_note],
                    ['Decided', row.resolved_at ? when(row.resolved_at) : null],
                  ]}
                />
              </Panel>
            </div>
          </>
        );
      }}
    </Loaded>
  );
}

function Pictures({ urls }: { urls: string[] }) {
  if (urls.length === 0) return null;
  return (
    <div className="admin__pictures">
      {urls.map((url) => (
        <a key={url} href={url} target="_blank" rel="noopener noreferrer">
          {/* A short-lived link to private storage: no image service can keep it. */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={url} alt="Proof" loading="lazy" />
        </a>
      ))}
    </div>
  );
}

function Decide({ row, onDone }: { row: Dispute; onDone: () => void }) {
  const { call } = useAdmin();
  const [outcome, setOutcome] = useState<keyof typeof OUTCOME | ''>('');
  const [cancel, setCancel] = useState(false);
  const [end, setEnd] = useState(false);
  const [direction, setDirection] = useState('CREDIT_CREATOR');
  const [amount, setAmount] = useState('');
  const [other, setOther] = useState('');
  const right = outcome === 'UPHELD' || outcome === 'PARTIAL';
  const about = row.kind === 'ATTRIBUTION' && row.attribution_id !== null;
  const paisa = amount.trim() ? takaToPaisa(amount) : 0;
  const deal = other.trim();
  const ready = outcome !== '' && paisa !== null && (!deal || /^[0-9a-f-]{36}$/i.test(deal));

  // Every line here is one thing DisputeService.resolve does.
  const effects: string[] = [];
  if (outcome) {
    effects.push('The money it is about is free again.');
    if (right && about) effects.push(deal ? 'The order counts for the other deal; the first commission is cancelled.' : 'The order no longer counts for this creator; the commission is cancelled, or taken back if it was already paid.');
    if (right && cancel && !about) effects.push('The commission is cancelled, or taken back if it was already paid.');
    if (row.statement) effects.push(right ? `The statement of ${taka(row.statement.amount_paisa)} is not paid: the shop still owes it.` : `The statement of ${taka(row.statement.amount_paisa)} counts as paid.`);
    if (paisa) effects.push(`${taka(paisa)} ${direction === 'CREDIT_CREATOR' ? 'goes to the creator on top' : 'is taken back from the creator'}.`);
    if (right && end) effects.push('The deal between the two ends now.');
    effects.push('Both sides are told and read your reason. It cannot be undone.');
  }

  return (
    <Panel title="Decide" testId="dispute-decide">
      <Field label="Decision">
        <select className="input" value={outcome} onChange={(event) => setOutcome(event.target.value as typeof outcome)} data-testid="dispute-outcome">
          <option value="">Choose…</option>
          {Object.entries(OUTCOME).map(([code, name]) => (
            <option key={code} value={code}>
              {name}
            </option>
          ))}
        </select>
      </Field>
      {right && about ? (
        <Field label="Give the order to another deal: its id (optional)">
          <input className="input" autoComplete="off" value={other} onChange={(event) => setOther(event.target.value)} />
        </Field>
      ) : null}
      {right && !about && row.commission ? (
        <label className="choice">
          <input type="checkbox" checked={cancel} onChange={(event) => setCancel(event.target.checked)} /> Cancel the commission of {taka(row.commission.commission_paisa)}
        </label>
      ) : null}
      {right && row.contract_id ? (
        <label className="choice">
          <input type="checkbox" checked={end} onChange={(event) => setEnd(event.target.checked)} /> End the deal between them
        </label>
      ) : null}
      {outcome && row.commission ? (
        <div className="admin__row">
          <Field label="Move money too, in taka (optional)" hint={paisa === null ? 'Write it like 250 or 250.50' : undefined}>
            <input className="input" inputMode="decimal" value={amount} onChange={(event) => setAmount(event.target.value)} data-testid="dispute-amount" />
          </Field>
          <Field label="Which way">
            <select className="input" value={direction} onChange={(event) => setDirection(event.target.value)}>
              <option value="CREDIT_CREATOR">To the creator</option>
              <option value="DEBIT_CREATOR">Back from the creator</option>
            </select>
          </Field>
        </div>
      ) : null}
      {ready ? (
        <ReasonAction
          key={effects.join()}
          label="Decide it"
          primary
          reasonLabel="Why (both sides read it)"
          least={3}
          warn={
            <>
              What happens:
              {effects.map((line) => (
                <span key={line} className="admin__line">
                  {line}
                </span>
              ))}
            </>
          }
          testId="dispute-resolve"
          run={async (note) => {
            await call(`/market/disputes/${row.id}/resolve`, {
              method: 'POST',
              body: {
                outcome,
                note,
                adjustment_direction: paisa ? direction : null,
                adjustment_paisa: paisa ?? 0,
                void_commission: right && !about && cancel,
                end_contract: right && end,
                reattribute_contract_id: right && about && deal ? deal : null,
              },
            });
            onDone();
          }}
        />
      ) : null}
    </Panel>
  );
}
