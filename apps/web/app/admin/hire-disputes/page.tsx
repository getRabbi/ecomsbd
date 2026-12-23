'use client';

import { useState } from 'react';

import { Field, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { Both, DISPUTE_KIND, inWords, SIDE, type Names, type Sides } from '@/components/admin/market-parts';
import { Facts, Loaded, PageHead, Panel, words } from '@/components/admin/parts';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { paisaToTaka, taka, takaToPaisa, when } from '@/lib/admin-promos';

/** Disputes about a hire. The hire stands still until staff share out its money or let it go on. */

type Row = Sides & {
  id: string;
  hire_id: string;
  created_at: string;
  kind: string;
  state: string;
  opened_by_side: string;
  support_opened: boolean;
  summary: string;
  hire_from_state: string | null;
  protection: 'ESCROW' | 'DIRECT' | string;
  reserved_paisa: number;
  suggestion: { release_paisa: number; basis: string };
};

const OUTCOME = { UPHELD: 'The complaint is right', PARTIAL: 'Partly right', REJECTED: 'The complaint is not right' } as const;
const BASIS: Record<string, string> = {
  HOLDBACK_TO_SELLER: 'the hire was already paid; what was kept back goes to the shop',
  NOT_PUBLISHED: 'nothing was published',
  REMOVED_EARLY: 'paid for the days the post was up',
  SETTLE: 'the terms of the hire with the numbers read so far',
  AWAITING_READING: 'the view numbers are not read yet, so wait if you can',
};
const RESUMABLE = ['PUBLISHED', 'MEASURING', 'SETTLED'];

export default function HireDisputesPage() {
  const list = useAdminData<{ items: Row[]; shops: Names }>('/hire-disputes');
  return (
    <>
      <PageHead title="Hire disputes" hint="The oldest first. The hire and its money stand still until you decide." />
      <Loaded from={list}>
        {({ items, shops }) => (items.length === 0 ? <p className="admin__empty">No hire dispute is open.</p> : items.map((row) => <One key={row.id} row={row} shops={shops} onDone={list.reload} />))}
      </Loaded>
    </>
  );
}

function One({ row, shops, onDone }: { row: Row; shops: Names; onDone: () => void }) {
  const { call } = useAdmin();
  const [outcome, setOutcome] = useState<keyof typeof OUTCOME | ''>('');
  const [resume, setResume] = useState(false);
  const [text, setText] = useState(paisaToTaka(row.suggestion.release_paisa));
  const release = takaToPaisa(text);
  const canResume = RESUMABLE.includes(row.hire_from_state ?? 'MEASURING');
  const secured = row.protection === 'ESCROW';
  return (
    <Panel title={inWords(DISPUTE_KIND, row.kind)} testId="hire-dispute">
      <p className="admin__text">{row.summary}</p>
      <Facts
        items={[
          ['Between', <Both key="both" row={row} shops={shops} />],
          ['Opened', `${when(row.created_at)} by ${inWords(SIDE, row.opened_by_side)}${row.support_opened ? ', through us' : ''}`],
          ['The hire was', row.hire_from_state ? words(row.hire_from_state) : null],
          ['Money', secured ? `${taka(row.reserved_paisa)} is held for it` : 'the shop pays the creator itself'],
          ['The rules would give the creator', `${taka(row.suggestion.release_paisa)}: ${inWords(BASIS, row.suggestion.basis)}`],
        ]}
      />
      <div className="admin__row">
        <Field label="Decision">
          <select className="input" value={outcome} onChange={(event) => setOutcome(event.target.value as typeof outcome)} data-testid="hire-outcome">
            <option value="">Choose…</option>
            {Object.entries(OUTCOME).map(([code, name]) => (
              <option key={code} value={code}>
                {name}
              </option>
            ))}
          </select>
        </Field>
        {outcome && !resume ? (
          <Field label="To the creator, in taka" hint={release === null ? 'Write it like 250 or 250.50' : undefined}>
            <input className="input" inputMode="decimal" value={text} onChange={(event) => setText(event.target.value)} data-testid="hire-release" />
          </Field>
        ) : null}
      </div>
      {outcome && canResume ? (
        <label className="choice">
          <input type="checkbox" checked={resume} onChange={(event) => setResume(event.target.checked)} /> No money moves: the hire goes on where it was
        </label>
      ) : null}
      {outcome && (resume || release !== null) ? (
        <ReasonAction
          key={`${outcome}-${resume}-${release}`}
          label="Decide it"
          primary
          least={3}
          reasonLabel="Why (both sides read it)"
          warn={
            resume
              ? 'The hire goes on where it was. No money moves.'
              : secured
                ? `${taka(release)} goes to the creator. What is left of the held money goes back to the shop. The hire ends. This cannot be undone.`
                : `The creator should get ${taka(release)}: the shop pays it itself, nothing is held here. The hire ends. This cannot be undone.`
          }
          testId="hire-resolve"
          run={async (note) => {
            await call(`/hire-disputes/${row.id}/resolve`, { method: 'POST', body: { outcome, note, resume, release_paisa: resume ? null : release } });
            onDone();
          }}
        />
      ) : null}
    </Panel>
  );
}
