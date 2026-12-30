'use client';

import { useState } from 'react';

import { ErrorState } from '@/components/ui';
import { ApiError, api } from '@/lib/api';
import { cleanTrx, isBdMobile, isTrx, methodKey, refusalKey, type ReceivingAccount } from '@/lib/manual-payment';
import { useSession } from '@/lib/session';

/** Money sent by bKash or Nagad, and its TrxID: a person checks it before anything is given. */
export function TrxForm({ accounts, path, purchase, sendTo, action, onSent }: { accounts: ReceivingAccount[]; path: string; purchase: Record<string, unknown>; sendTo: string; action: string; onSent: () => void }) {
  const { t } = useSession();
  const methods = [...new Set(accounts.map((account) => account.method))];
  const [method, setMethod] = useState(methods[0] ?? 'BKASH');
  const [payer, setPayer] = useState('');
  const [trx, setTrx] = useState('');
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const refusal = error instanceof ApiError ? refusalKey(error.details) : null;
  const payerOk = isBdMobile(payer);
  const trxOk = isTrx(trx);

  async function send() {
    setChecked(true);
    if (!payerOk || !trxOk) return;
    setBusy(true);
    setError(null);
    try {
      await api.post(path, { ...purchase, method, payer_number: payer.trim(), trx_id: cleanTrx(trx) });
      setTrx('');
      setChecked(false);
      onSent();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div data-testid="trx-form">
      <div className="formgrid">
        <label className="field">
          <span className="field__label">{t('mp.method')}</span>
          <select className="input" value={method} onChange={(event) => setMethod(event.target.value as typeof method)}>
            {methods.map((value) => (
              <option key={value} value={value}>
                {t(methodKey(value))}
              </option>
            ))}
          </select>
        </label>
        <div className="field">
          <span className="field__label">{sendTo}</span>
          {accounts
            .filter((account) => account.method === method)
            .map((account) => (
              <strong key={account.number}>
                {account.number}
                {account.label ? ` · ${account.label}` : ''}
              </strong>
            ))}
        </div>
        <label className="field">
          <span className="field__label">{t('mp.payer')}</span>
          <input className="input" inputMode="tel" autoComplete="tel" value={payer} aria-invalid={checked && !payerOk} onChange={(event) => setPayer(event.target.value)} />
        </label>
        <label className="field">
          <span className="field__label">{t('mp.trx')}</span>
          <input className="input" autoCapitalize="characters" spellCheck={false} value={trx} aria-invalid={checked && !trxOk} onChange={(event) => setTrx(event.target.value)} />
          <span className="field__hint">{t('mp.trxHint')}</span>
        </label>
      </div>
      {checked && (!payerOk || !trxOk) ? <p className="field__error">{t('mp.invalid')}</p> : null}
      {refusal ? <p className="field__error">{t(refusal)}</p> : error ? <ErrorState error={error} /> : null}
      <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void send()} data-testid="trx-send">
        {action}
      </button>
    </div>
  );
}
