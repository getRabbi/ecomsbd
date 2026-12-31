'use client';

import { useEffect, useRef, useState, type ReactNode } from 'react';

import { useSums } from '@/components/studio/parts';

import { upload } from '@/lib/api';
import { PAY_METHODS, paidRef, type PayMethod } from '@/lib/market-money';
import { errorMessage } from '@/lib/orders';
import { phoneText, trxNote, trxOk, trxText } from '@/lib/seller-pay';

import { PayMark } from '../parts';

/** Copies one value and says so for a moment. */
function Copy({ value, what }: { value: string; what: string }) {
  const { t } = useSums();
  const [done, setDone] = useState(false);
  const timer = useRef(0);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  return (
    <button
      type="button"
      className="sf-btn"
      aria-label={`${t('s.pay.copy')}: ${what}`}
      onClick={() =>
        void navigator.clipboard?.writeText(value).then(
          () => {
            setDone(true);
            window.clearTimeout(timer.current);
            timer.current = window.setTimeout(() => setDone(false), 2500);
          },
          () => undefined,
        )
      }
    >
      <span aria-live="polite">{t(done ? 's.pay.copied' : 's.pay.copy')}</span>
    </button>
  );
}

/** Where the money goes: the full number and the sum, each with its copy button (D17). */
export function PayTo({ to, name, paisa }: { to: Record<string, string>; name: string; paisa: number }) {
  const { t, money, num } = useSums();
  const kind = to.kind === 'BANK' || to.kind === 'NAGAD' ? to.kind : 'BKASH';
  const number = (kind === 'BANK' ? to.account_number : to.number) ?? '';
  const label = t(`s.pay.number.${kind}`, { name });
  const more = kind === 'BANK' ? ([['s.pay.bank', to.bank_name], ['s.pay.account', to.account_name], ['s.pay.branch', to.branch]] as const).filter(([, value]) => value) : [];
  return (
    <>
      <div className="sl-payto" data-testid="pay-to">
        <div>
          <PayMark method={kind} />
          <span>
            <small>{label}</small>
            <b className="breakall">{num(kind === 'BANK' ? number : phoneText(number))}</b>
          </span>
          <Copy value={number} what={label} />
        </div>
        {more.map(([key, value]) => (
          <div key={key}>
            <span>
              <small>{t(key)}</small>
              <b>{value}</b>
            </span>
          </div>
        ))}
        <div>
          <span>
            <small>{t('s.pay.amount')}</small>
            <b>{money(paisa)}</b>
          </span>
          {/* Plain digits, so a payment app takes them. */}
          <Copy value={String(paisa / 100)} what={t('s.pay.amount')} />
        </div>
      </div>
      <p className="sf-soft">{t(`s.pay.use.${kind}`)}</p>
    </>
  );
}

/**
 * "2. Tell us you sent it": the TrxID in the form its method has, or a screenshot instead.
 * `proof` is where a screenshot goes; without it only the TrxID is asked.
 */
export function PayForm({
  name,
  usual,
  proof,
  busy,
  label,
  onSend,
  children,
}: {
  name: string;
  /** The creator's own method: most payments go there. */
  usual: PayMethod | null;
  proof?: string;
  busy: boolean;
  label: string;
  onSend: (reference: string | null) => Promise<unknown>;
  children?: ReactNode;
}) {
  const { t } = useSums();
  const [method, setMethod] = useState<PayMethod>(usual ?? 'CASH');
  const [other, setOther] = useState(usual === null);
  const [trx, setTrx] = useState('');
  const [shot, setShot] = useState<File | null>(null);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const note = trxNote(method, trx);
  // A screenshot stands in for the TrxID, but a wrong TrxID is never sent beside it.
  const ready = method === 'CASH' || note === 'ok' || (shot !== null && !trx);

  async function send() {
    setSending(true);
    setError(null);
    try {
      if (shot && proof) {
        const form = new FormData();
        form.append('image', shot);
        try {
          await upload(proof, form);
        } catch {
          setError(t('s.pay.shotBad'));
          return;
        }
      }
      await onSend(paidRef(method, trxOk(method, trx) ? trx : ''));
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setSending(false);
    }
  }

  return (
    <form
      className="sl-payform"
      data-testid="pay-form"
      onSubmit={(event) => {
        event.preventDefault();
        if (ready) void send();
      }}
    >
      {other ? (
        <label className="sf-field">
          <span>{t('s.pay.how')}</span>
          <select className="sf-input" value={method} onChange={(event) => setMethod(event.target.value as PayMethod)} data-testid="pay-method">
            {PAY_METHODS.map((value) => (
              <option key={value} value={value}>
                {t(`s.pay.method.${value}`)}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      {method === 'CASH' ? (
        <p className="sf-soft">{t('s.pay.cash', { name })}</p>
      ) : (
        <div>
          <label className="sf-field">
            <span>{t(`s.pay.trx.${method}`)}</span>
            <input
              className="sf-input sl-trx"
              value={trx}
              placeholder={t('s.pay.trxLike')}
              autoCapitalize="characters"
              autoComplete="off"
              autoCorrect="off"
              spellCheck={false}
              enterKeyHint="done"
              aria-describedby="trx-note"
              onChange={(event) => setTrx(trxText(method, event.target.value))}
              data-testid="pay-trx"
            />
          </label>
          <p id="trx-note" className="sl-trxnote" role="status" data-note={note}>
            {t(`s.pay.note.${note}`, { name })}
          </p>
        </div>
      )}
      <div className="sl-payform__other">
        {proof ? (
          <label className="sf-link">
            {t(shot ? 's.pay.shotOther' : 's.pay.shot')}
            <input className="sf-hidden" type="file" accept="image/jpeg,image/png,image/webp" onChange={(event) => setShot(event.target.files?.[0] ?? null)} data-testid="pay-shot" />
          </label>
        ) : null}
        {other ? null : (
          <button type="button" className="sf-link" onClick={() => setOther(true)}>
            {t('s.pay.otherWay')}
          </button>
        )}
      </div>
      {shot ? (
        <p className="sf-soft" role="status">
          {t('s.pay.shotOn', { name })}
        </p>
      ) : null}
      {error ? (
        <p className="sf-bad" role="alert">
          {error}
        </p>
      ) : null}
      {children}
      <button type="submit" className="sf-btn sf-btn--main sf-btn--big sf-btn--wide" disabled={!ready || busy || sending} data-testid="pay-send">
        {sending ? t('s.pay.sending') : label}
      </button>
    </form>
  );
}
