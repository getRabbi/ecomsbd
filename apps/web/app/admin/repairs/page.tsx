'use client';

import { useState } from 'react';

import { Field, useAdmin } from '@/components/admin/AdminConsole';
import { PageHead, Panel, ShopPicker } from '@/components/admin/parts';
import { ReasonAction } from '@/components/admin/ReasonAction';
import { taka } from '@/lib/admin-promos';

/**
 * Repairs for one broken thing at a time. Others live with what they repair: a failed job on
 * Failed jobs, a service that stopped on Couriers, a flag on Flags, free days on Codes and credit.
 */

type Result = { outcome: string; detail: string; data: Record<string, unknown> };
type Need = 'shop' | 'id';
type Repair = { action: string; title: string; about: string; need: Need; idLabel?: string; warn: string };

const REPAIRS: Repair[] = [
  { action: 'rebuild_money_summary', title: "Check a shop's money", about: 'Counts what couriers owe the shop in two ways and says if they agree.', need: 'shop', warn: 'It only looks. Nothing is changed.' },
  { action: 'reconcile_subscription', title: 'Ask the payment provider about a plan', about: 'For a shop that paid by bKash or Google Play but its plan here is wrong.', need: 'shop', warn: 'The plan is set to what the provider says.' },
  { action: 'reverse_reconciliation_match', title: 'Undo a payout matched to the wrong parcel', about: 'The seller can match it again after that.', need: 'id', idLabel: 'Payout line id', warn: 'Two entries go into the shop’s books that undo the match. The old ones stay.' },
  { action: 'rerun_payout_parser', title: 'Read a payout statement again', about: 'After we taught the reader a new courier file.', need: 'id', idLabel: 'Statement file id', warn: 'It only says what it reads now. The seller still imports it.' },
  { action: 'retry_notification', title: 'Show a notice again', about: 'The notice is new again in the seller’s bell.', need: 'id', idLabel: 'Notice id', warn: 'The seller sees it as unread. No SMS or push is sent.' },
];

export default function RepairsPage() {
  const { call } = useAdmin();
  const [rebuilt, setRebuilt] = useState<Record<string, number> | null>(null);
  return (
    <>
      <PageHead title="Repairs" hint="Each one is written in the audit log with your reason." />
      {REPAIRS.map((repair) => (
        <One key={repair.action} repair={repair} />
      ))}
      <Panel title="Build the public marketplace pages again" hint="When a listing or a profile looks old to others. It also runs by itself.">
        <ReasonAction
          label="Build again"
          least={0}
          reasonLabel="Note (optional)"
          warn="It takes some seconds. Nothing is lost."
          testId="repair-projections"
          run={async () => setRebuilt(await call('/market/projections/rebuild', { method: 'POST' }))}
        />
        {rebuilt ? (
          <p className="admin__done" role="status">
            Done:{' '}
            {Object.entries(rebuilt)
              .map(([name, count]) => `${name.replace(/_/g, ' ')} ${count}`)
              .join(', ')}
          </p>
        ) : null}
      </Panel>
    </>
  );
}

function One({ repair }: { repair: Repair }) {
  const { call } = useAdmin();
  const [shop, setShop] = useState<{ tenant_id: string; name: string } | null>(null);
  const [text, setText] = useState('');
  const [result, setResult] = useState<Result | null>(null);
  const given = text.trim();
  const ready = repair.need === 'shop' ? shop !== null : /^[0-9a-f-]{36}$/i.test(given);
  const good = result?.outcome === 'SUCCEEDED';
  return (
    <Panel title={repair.title} hint={repair.about} testId={`repair-${repair.action}`}>
      {repair.need === 'shop' ? (
        <ShopPicker label="Shop" value={shop} onChange={setShop} />
      ) : (
        <Field label={repair.idLabel ?? 'Id'}>
          <input className="input" autoComplete="off" value={text} onChange={(event) => setText(event.target.value)} />
        </Field>
      )}
      {ready ? (
        <ReasonAction
          label="Do it"
          warn={repair.warn}
          testId={`repair-go-${repair.action}`}
          run={async (reason) => {
            setResult(null);
            setResult(
              await call<Result>(`/repairs/${repair.action}`, {
                method: 'POST',
                body: {
                  reason,
                  idempotency_key: crypto.randomUUID(),
                  ...(repair.need === 'shop' ? { tenant_id: shop?.tenant_id } : { target_id: given }),
                },
              }),
            );
          }}
        />
      ) : null}
      {result ? (
        <div className={good ? 'admin__done' : 'formerror'} role="status">
          {result.detail}
          {Object.entries(result.data)
            .filter(([key]) => key.endsWith('_paisa'))
            .map(([key, value]) => (
              <div key={key}>
                {key.replace('_paisa', '').replace(/_/g, ' ')}: {taka(Number(value))}
              </div>
            ))}
        </div>
      ) : null}
    </Panel>
  );
}
