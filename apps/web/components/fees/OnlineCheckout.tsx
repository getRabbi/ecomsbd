'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useId, useRef, useState, type FormEvent } from 'react';

import { ErrorState } from '@/components/ui';
import { ApiError, api } from '@/lib/api';
import { fillFee, taka } from '@/lib/fees';
import { formatDate } from '@/lib/money';
import {
  BUYER_FIELDS,
  EMPTY_BUYER,
  TERMS,
  buyerProblems,
  cleanBuyer,
  askFor,
  onlineCopy,
  openTry,
  resultHref,
  safeRedirect,
  startRefusal,
  type Asked,
  type Buyer,
  type OnlineOffer,
  type OnlinePayment,
  type Purchase,
  type StartAnswer,
} from '@/lib/online-pay';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

const AUTO: Record<keyof Buyer, string> = {
  name: 'name',
  phone: 'tel',
  email: 'email',
  address: 'street-address',
  city: 'address-level2',
  state: 'address-level1',
  postcode: 'postal-code',
};

/** 32 letters and digits nobody can guess: one per intent, sent again by a second click. */
function newKey(): string {
  return [...crypto.getRandomValues(new Uint8Array(16))].map((byte) => byte.toString(16).padStart(2, '0')).join('');
}

/**
 * Pay once on the hosted page, for a plan, a pack or a fee invoice (web only: the API offers it
 * to nobody else). The price is the server's; the buyer agrees to a total, and another total is
 * shown and agreed to again. The page opens in this tab, and coming back proves nothing: the
 * result page asks the server.
 */
export function OnlineCheckout({
  purchase,
  item,
  detail,
  totalPaisa,
  offer,
  once,
  agree,
}: {
  purchase: Purchase;
  item: string;
  detail?: string;
  totalPaisa: number;
  offer: OnlineOffer;
  /** Other words where the usual "paid once" and refund rule do not fit: money for the balance. */
  once?: string;
  agree?: string;
}) {
  const { locale } = useSession();
  const c = onlineCopy[locale];
  const router = useRouter();
  const id = useId();
  const known = useApi<Buyer>('/billing/online/buyer');
  const history = useApi<OnlinePayment[]>('/billing/online');
  const [typed, setTyped] = useState<Partial<Buyer>>({});
  const [agreed, setAgreed] = useState(false);
  const [separate, setSeparate] = useState(false);
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [ended, setEnded] = useState(false);
  const [error, setError] = useState<unknown>(null);
  /** A total the server named after the shown one was refused, and which one that was. */
  const [renamed, setRenamed] = useState<{ from: number; to: number } | null>(null);
  const kept = useRef<Asked | null>(null);
  const form = useRef<HTMLFormElement>(null);

  // The browser's Back button may bring this page back as it was: ready to be used again.
  useEffect(() => {
    const back = (event: PageTransitionEvent) => {
      if (event.persisted) setBusy(false);
    };
    window.addEventListener('pageshow', back);
    return () => window.removeEventListener('pageshow', back);
  }, []);

  const total = renamed && renamed.from === totalPaisa ? renamed.to : totalPaisa;
  const buyer: Buyer = { ...EMPTY_BUYER, ...known.data, ...typed };
  const wrong = checked ? buyerProblems(buyer) : [];
  const earlier = openTry(history.data, purchase);
  const refusal = error instanceof ApiError ? startRefusal(error.details) : null;
  const paidAs = error instanceof ApiError && refusal === 'alreadyPaid' && typeof error.details?.payment === 'string' ? error.details.payment : null;

  async function pay(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setChecked(true);
    const first = buyerProblems(buyer)[0] ?? (agreed ? null : 'agree');
    if (first) {
      form.current?.querySelector<HTMLInputElement>(`[name="${first}"]`)?.focus();
      return;
    }
    setBusy(true);
    setEnded(false);
    setError(null);
    const ask = askFor(purchase, total, kept.current, earlier?.merchant_txn_id ?? null, separate, newKey);
    kept.current = ask;
    try {
      const answer = await api.post<StartAnswer>('/billing/online/start', {
        ...purchase,
        expected_total_paisa: total,
        request_key: ask.key,
        ...(ask.retryOf ? { retry_of: ask.retryOf } : {}),
        buyer: { ...cleanBuyer(buyer), country: 'BD' },
        consent: true,
      });
      kept.current = { ...ask, number: answer.payment.merchant_txn_id };
      const url = answer.action === 'REDIRECT' ? safeRedirect(answer.redirect_url) : null;
      if (url) {
        window.location.assign(url);
        return; // Still busy: the page is leaving.
      }
      if (answer.action === 'RETRY') {
        kept.current = null;
        setEnded(true);
        history.reload();
        setBusy(false);
        return;
      }
      router.push(resultHref(answer.payment.merchant_txn_id));
    } catch (caught) {
      if (caught instanceof ApiError && startRefusal(caught.details) === 'changed' && typeof caught.details?.amount_paisa === 'number') {
        setRenamed({ from: totalPaisa, to: caught.details.amount_paisa });
      }
      setError(caught);
      setBusy(false);
    }
  }

  const amount = taka(total, locale);
  return (
    <form ref={form} noValidate className="onlinepay" onSubmit={(event) => void pay(event)} aria-labelledby={`${id}-title`} data-testid="online-pay">
      <h3 className="card__title" id={`${id}-title`}>
        {c.title}
      </h3>
      <dl className="onlinepay__sum">
        <div>
          <dt>
            {item}
            {detail ? <small>{detail}</small> : null}
          </dt>
          <dd>{amount}</dd>
        </div>
        <div>
          <dt>{c.total}</dt>
          <dd>
            <strong data-testid="online-total">{amount}</strong>
          </dd>
        </div>
      </dl>
      <p className="card__hint">{once ?? c.once}</p>

      {earlier ? (
        <div className="onlinepay__earlier" data-testid="online-earlier">
          <p>{fillFee(c.pending, { date: formatDate(earlier.created_at, { locale }) })}</p>
          <p>{c.pendingAgain}</p>
          <p>
            <Link href={resultHref(earlier.merchant_txn_id)}>{c.see}</Link>
          </p>
          {'invoice_id' in purchase ? null : (
            <label className="choice">
              <input type="checkbox" checked={separate} onChange={(event) => setSeparate(event.target.checked)} data-testid="online-separate" /> {c.separate}
            </label>
          )}
        </div>
      ) : null}

      <p className="card__hint">{c.shared}</p>
      <div className="formgrid">
        {BUYER_FIELDS.map((field) => {
          const bad = wrong.includes(field);
          return (
            <label className="field" key={field}>
              <span className="field__label">{c.fields[field]}</span>
              <input
                className="input"
                name={field}
                type={field === 'email' ? 'email' : field === 'phone' ? 'tel' : 'text'}
                inputMode={field === 'postcode' ? 'numeric' : undefined}
                autoComplete={AUTO[field]}
                maxLength={field === 'address' ? 200 : 120}
                required
                value={buyer[field]}
                aria-invalid={bad}
                aria-describedby={bad ? `${id}-${field}` : undefined}
                onChange={(event) => setTyped({ ...typed, [field]: event.target.value })}
              />
              {bad ? (
                <span className="field__error" id={`${id}-${field}`}>
                  {c.fixes[field]}
                </span>
              ) : null}
            </label>
          );
        })}
      </div>

      <label className="choice">
        <input
          type="checkbox"
          name="agree"
          checked={agreed}
          aria-invalid={checked && !agreed}
          aria-describedby={checked && !agreed ? `${id}-agree` : undefined}
          onChange={(event) => setAgreed(event.target.checked)}
          data-testid="online-agree"
        />{' '}
        <span>
          {(agree ?? c.agree).split('{terms}')[0]}
          <a href={TERMS[locale]} target="_blank" rel="noreferrer">
            {c.terms}
          </a>
          {(agree ?? c.agree).split('{terms}')[1]}
        </span>
      </label>
      {checked && !agreed ? (
        <p className="field__error" id={`${id}-agree`}>
          {c.agreeFirst}
        </p>
      ) : null}

      <div aria-live="polite">
        {refusal === 'changed' ? <p className="field__error">{fillFee(c.changed, { amount })}</p> : null}
        {refusal === 'unavailable' ? <p className="field__error">{c.unavailable}</p> : null}
        {refusal === 'alreadyPaid' ? (
          <p className="field__error">
            {c.alreadyPaid} {paidAs ? <Link href={resultHref(paidAs)}>{c.see}</Link> : null}
          </p>
        ) : null}
        {error && !refusal ? <ErrorState error={error} /> : null}
        {ended ? <p className="field__error">{c.notStarted}</p> : null}
        {busy ? <p className="card__hint">{c.going}</p> : null}
      </div>

      <button type="submit" className="onlinepay__button" disabled={busy} data-testid="online-pay-go">
        <strong>{fillFee(c.pay, { amount })}</strong>
        {/* EPS's own picture; what the button does is the text above. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/brand/eps/pay-with-eps.png" alt="" width={760} height={138} decoding="async" />
      </button>
      {offer.merchant_name ? <p className="card__hint">{fillFee(c.merchant, { merchant: offer.merchant_name })}</p> : null}
    </form>
  );
}
