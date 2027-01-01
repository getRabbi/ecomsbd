'use client';

import { useState } from 'react';

import { CodeField } from '@/components/fees/CodeField';
import { OnlineCheckout } from '@/components/fees/OnlineCheckout';
import { Card, Chip, ErrorState, type Tone } from '@/components/ui';
import { ApiError, api } from '@/lib/api';
import { feesCopy, fillFee, notUsableKeys, taka, type Packs } from '@/lib/fees';
import { formatDate } from '@/lib/money';
import { isBdMobile, isTrx, cleanTrx, methodKey, refusalKey, stateKey, type ManualPaymentSubmission, type SubmissionState } from '@/lib/manual-payment';
import { isOnline, onlineCopy, showForm } from '@/lib/online-pay';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

const STATE_TONE: Record<SubmissionState, Tone> = { SUBMITTED: 'warn', APPROVED: 'good', REJECTED: 'bad' };

/**
 * Fees program P6: SMS and call packs on the web, paid online or by bKash or Nagad with a
 * TrxID. The API says whether packs are on sale and which way is open; a person checks a TrxID
 * before the credit arrives.
 */
export function PackShop({ data, start, onChanged }: { data: Packs; /** The pack that was picked before. */ start?: string; onChanged: () => void }) {
  const { t, locale } = useSession();
  const c = feesCopy[locale];
  const history = useApi<ManualPaymentSubmission[]>('/billing/manual-payments');
  const methods = [...new Set(data.accounts.map((account) => account.method))];
  const [code, setCode] = useState(start ?? data.packs[0]?.code ?? '');
  const [method, setMethod] = useState(methods[0] ?? 'BKASH');
  const [payer, setPayer] = useState('');
  const [trx, setTrx] = useState('');
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [payOnline, setPayOnline] = useState(false);
  /** The button gives way to the form, so the focus goes there. */
  function open() {
    setPayOnline(true);
    showForm('pack-pay');
  }
  const [error, setError] = useState<unknown>(null);
  const pack = data.packs.find((item) => item.code === code);
  const price = pack ? pack.price.amount_paisa - pack.discount_paisa : 0;
  const refusal = error instanceof ApiError ? refusalKey(error.details) : null;
  const payerOk = isBdMobile(payer);
  const trxOk = isTrx(trx);

  async function pay() {
    setChecked(true);
    setSent(false);
    if (!payerOk || !trxOk) return;
    setBusy(true);
    setError(null);
    try {
      await api.post('/billing/packs/pay', { pack_code: code, method, payer_number: payer.trim(), trx_id: cleanTrx(trx) });
      setTrx('');
      setChecked(false);
      setSent(true);
      history.reload();
      onChanged();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  // E8: while SMS and calls are free, the day that ends is said first.
  const ahead = data.free_until ? <p data-testid="packs-ahead">{fillFee(c.packsAhead, { date: formatDate(data.free_until, { locale }) })}</p> : null;
  // A pack of a service that does not run for this shop is never offered, only explained.
  const closed = notUsableKeys(data).map((key) => (
    <p key={key} className="card__hint" data-testid={`packs-${key}`}>
      {c[key]}
    </p>
  ));
  const online = data.online?.available ? data.online : null;
  if ((!data.available && !online) || !pack) {
    const why = data.unavailable_reason;
    return (
      <Card title={c.packsTitle}>
        {ahead}
        {why === 'FREE_NOW' ? null : (
          <ul className="linklist" data-testid="packs-list">
            {data.packs.map((item) => (
              <li key={item.code}>
                {locale === 'bn' ? item.name_bn : item.name_en} · <strong>{taka(item.price.amount_paisa - item.discount_paisa, locale)}</strong>
              </li>
            ))}
          </ul>
        )}
        {closed}
        {data.packs.length > 0 || closed.length === 0 ? (
          <p className="card__hint">{why === 'FREE_NOW' ? c.packsFree : why === 'NO_ACCOUNTS' ? c.packsNoNumber : c.packsOff}</p>
        ) : null}
      </Card>
    );
  }
  // Online payments have their own list on this page.
  const payments = (history.data ?? []).filter((row) => row.pack_code && !isOnline(row));
  const o = onlineCopy[locale];
  const byTrx = (
    <>
      <p className="card__hint">{c.packsSend}</p>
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
          <span className="field__label">{fillFee(c.sendTo, { amount: taka(price, locale) })}</span>
          {data.accounts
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
      {sent ? <p role="status">{c.paid}</p> : null}
      <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void pay()} data-testid="pack-pay">
        {c.pay}
      </button>
    </>
  );
  return (
    <Card title={c.packsTitle} hint={c.packsIntro}>
      {ahead}
      <fieldset style={{ border: 0, padding: 0, margin: 0 }} data-testid="packs">
        <legend className="field__label">{c.choose}</legend>
        {data.packs.map((item) => (
          <label className="choice" key={item.code}>
            <input type="radio" name="pack" checked={item.code === code} onChange={() => setCode(item.code)} />{' '}
            {locale === 'bn' ? item.name_bn : item.name_en} · {item.discount_paisa ? <s>{taka(item.price.amount_paisa, locale)}</s> : null}{' '}
            <strong>{taka(item.price.amount_paisa - item.discount_paisa, locale)}</strong>
          </label>
        ))}
      </fieldset>
      {closed}
      {pack.switched_off ? <p className="card__hint" data-testid="packs-calls-off">{c.callsOff}</p> : null}
      <CodeField context={{ place: 'PACK', pack_code: code }} onUsed={onChanged} label={c.packCode} />
      {online && !payOnline ? (
        <p>
          <button type="button" className="btn btn--primary" onClick={open} data-testid="pack-online">
            {o.open}
          </button>
        </p>
      ) : null}
      {online && payOnline ? (
        <div id="pack-pay" tabIndex={-1}>
          <OnlineCheckout
            key={code}
            purchase={{ pack_code: code }}
            item={locale === 'bn' ? pack.name_bn : pack.name_en}
            detail={o.lasts}
            totalPaisa={price}
            offer={online}
          />
        </div>
      ) : null}
      {data.available && online ? (
        <details className="onlinepay__other">
          <summary>{o.orManual}</summary>
          {byTrx}
        </details>
      ) : null}
      {data.available && !online ? byTrx : null}
      {payments.length ? (
        <>
          <h3 className="card__title" style={{ marginTop: 18 }}>{t('mp.history')}</h3>
          {payments.map((row) => (
            <div key={row.id} style={{ padding: '8px 0', borderBottom: '1px solid var(--stroke)' }}>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                <strong>{taka(row.amount.amount_paisa, locale)}</strong>
                <span>
                  {t(methodKey(row.method))} · {row.trx_id}
                </span>
                <Chip label={t(stateKey(row.state))} tone={STATE_TONE[row.state]} />
              </div>
              {row.state === 'REJECTED' && row.reason ? <p className="card__hint">{t('mp.why', { reason: row.reason })}</p> : null}
            </div>
          ))}
        </>
      ) : null}
    </Card>
  );
}
