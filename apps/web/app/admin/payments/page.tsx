'use client';

import { useState } from 'react';

import { Field, Problem, problem, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { TrxPayments } from '@/components/admin/TrxPayments';
import { LogoLoader } from '@/components/Loader';

/**
 * The TrxID payments to check, then the bKash and Nagad numbers sellers send money to. Saving replaces the whole list and
 * sellers see it at once, so it takes a tick that the numbers were checked, and a reason.
 */

type Account = { method: 'BKASH' | 'NAGAD'; number: string; label: string };
type Saved = { accounts: Account[]; source: 'ADMIN' | 'SERVER'; enabled: boolean };

const METHODS = { BKASH: 'bKash', NAGAD: 'Nagad' } as const;
const MOST = 6;

export default function PaymentsPage() {
  const { data, error, reload } = useAdminData<Saved>('/payments/accounts');
  return (
    <>
      <header className="admin__head">
        <h1>Payments</h1>
      </header>
      <TrxPayments />
      {data ? <Accounts key={JSON.stringify(data)} saved={data} onSaved={reload} /> : error ? <Problem text={error} /> : <LogoLoader label="Loading…" />}
    </>
  );
}

function Accounts({ saved, onSaved }: { saved: Saved; onSaved: () => void }) {
  const admin = useAdmin();
  const [rows, setRows] = useState<Account[]>(saved.accounts);
  const [reason, setReason] = useState('');
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const canSet = admin.can('admin.provider_credentials_write');
  const changed = JSON.stringify(rows) !== JSON.stringify(saved.accounts);

  // Any edit takes the tick away: it was given for the numbers as they were.
  function edit(next: Account[]) {
    setRows(next);
    setChecked(false);
    setFailed(null);
  }
  const set = (index: number, part: Partial<Account>) => edit(rows.map((row, at) => (at === index ? { ...row, ...part } : row)));

  async function save() {
    setBusy(true);
    setFailed(null);
    try {
      await admin.call('/payments/accounts', { method: 'PUT', body: { accounts: rows, reason } });
      onSaved();
    } catch (caught) {
      setFailed(problem(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card card__body">
      <h2>Numbers sellers pay to</h2>
      <p data-testid="payment-state">
        <span className={saved.enabled && saved.accounts.length ? 'chip chip--good' : 'chip chip--warn'}>
          {!saved.enabled ? 'Payments are switched off' : saved.accounts.length ? 'Sellers can pay' : 'No number: sellers cannot pay'}
        </span>
      </p>
      <p className="card__hint">Sellers on the web send money here and type the TrxID. Play builds never show it.</p>
      {rows.map((row, index) => (
        <div className="admin__row" key={index} data-testid="payment-account">
          <Field label="Wallet">
            <select className="input" value={row.method} disabled={!canSet} onChange={(event) => set(index, { method: event.target.value as Account['method'] })}>
              {Object.entries(METHODS).map(([code, name]) => (
                <option key={code} value={code}>
                  {name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Number">
            <input className="input" inputMode="tel" autoComplete="off" placeholder="01XXXXXXXXX" maxLength={20} value={row.number} disabled={!canSet} onChange={(event) => set(index, { number: event.target.value })} />
          </Field>
          <Field label="Type, as sellers see it">
            <input className="input" autoComplete="off" placeholder="Personal" maxLength={40} value={row.label} disabled={!canSet} onChange={(event) => set(index, { label: event.target.value })} />
          </Field>
          {canSet ? (
            <button type="button" className="btn btn--ghost btn--sm" style={{ marginBottom: 12 }} onClick={() => edit(rows.filter((_, at) => at !== index))}>
              Remove
            </button>
          ) : null}
        </div>
      ))}
      {canSet ? (
        <>
          <button type="button" className="btn btn--ghost btn--sm" disabled={rows.length >= MOST} onClick={() => edit([...rows, { method: 'BKASH', number: '', label: 'Personal' }])} data-testid="payment-add">
            Add a number
          </button>
          {changed ? (
            <>
              <label className="choice">
                <input type="checkbox" checked={checked} onChange={(event) => setChecked(event.target.checked)} data-testid="payment-checked" />{' '}
                {rows.length ? 'I checked every number in my own bKash or Nagad app' : 'Sellers will not be able to pay by bKash or Nagad'}
              </label>
              <div className="admin__row">
                <Field label="Reason, 8 letters or more (audited)">
                  <input className="input" value={reason} maxLength={400} onChange={(event) => setReason(event.target.value)} style={{ minWidth: 260 }} />
                </Field>
                <button type="button" className="btn btn--primary" style={{ marginBottom: 12 }} disabled={busy || !checked || reason.trim().length < 8 || rows.some((row) => !row.number.trim())} onClick={() => void save()} data-testid="payment-save">
                  Save
                </button>
              </div>
            </>
          ) : null}
        </>
      ) : (
        <p className="card__hint">Only a super admin can change these.</p>
      )}
      <Problem text={failed} />
    </section>
  );
}
