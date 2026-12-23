'use client';

import { useState } from 'react';

import { Field, Problem, problem, useAdmin } from '@/components/admin/AdminConsole';
import { ShopPicker } from '@/components/admin/parts';
import { count } from '@/lib/admin-promos';

/**
 * Support gives one shop SMS or calls, outside any promotion: a reason is required, the API
 * audits it and writes it to the promotion ledger (PLANS_PROMPT.md Q2). Used on the codes
 * page and on a shop's own page.
 */

/** Support: SMS or calls for one shop, outside any promotion. */
export function GiveCredit({ shop: given, onGiven }: { shop?: { tenant_id: string; name: string }; onGiven?: () => void }) {
  const { call } = useAdmin();
  const [chosen, setChosen] = useState<{ tenant_id: string; name: string } | null>(null);
  const shop = given ?? chosen;
  const [kind, setKind] = useState<'sms' | 'calls'>('sms');
  const [units, setUnits] = useState('');
  const [reason, setReason] = useState('');
  // The same key until it worked, so a second click after a lost answer gives nothing twice.
  const [key, setKey] = useState(() => crypto.randomUUID());
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const amount = count(units);

  async function give() {
    setBusy(true);
    setFailed(null);
    setDone(null);
    try {
      await call(kind === 'sms' ? `/sms/credits/${shop?.tenant_id}/packs` : `/voice/credits/${shop?.tenant_id}/packs`, {
        method: 'POST',
        body: { [kind === 'sms' ? 'units' : 'calls']: amount, reason, idempotency_key: key },
      });
      setKey(crypto.randomUUID());
      setDone(`${amount} ${kind === 'sms' ? 'SMS' : 'calls'} given to ${shop?.name}. They last 90 days.`);
      setUnits('');
      setReason('');
      onGiven?.();
    } catch (caught) {
      setFailed(problem(caught));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="card card__body">
      <h2>{given ? 'Give SMS or calls' : 'Give one shop SMS or calls'}</h2>
      {given ? null : <ShopPicker label="Shop" kind="SELLER" value={chosen} onChange={setChosen} />}
      <div className="admin__row">
        <Field label="What">
          <select className="input" value={kind} onChange={(event) => setKind(event.target.value as 'sms' | 'calls')}>
            <option value="sms">SMS</option>
            <option value="calls">Calls</option>
          </select>
        </Field>
        <Field label="How many">
          <input className="input" inputMode="numeric" value={units} onChange={(event) => setUnits(event.target.value)} />
        </Field>
        <Field label="Reason, 8 letters or more (audited)">
          <input className="input" value={reason} maxLength={400} onChange={(event) => setReason(event.target.value)} style={{ minWidth: 260 }} />
        </Field>
        <button type="button" className="btn btn--primary" disabled={busy || !shop || !amount || reason.trim().length < 8} onClick={() => void give()}>
          Give
        </button>
      </div>
      {done ? (
        <p className="admin__done" role="status">
          {done}
        </p>
      ) : null}
      <Problem text={failed} />
    </section>
  );
}
