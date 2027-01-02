'use client';

import Link from 'next/link';
import { useEffect, useRef, useState, type FormEvent } from 'react';

import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { pct } from '@/lib/fees';
import { feeChanged, requestKey, takaToPaisa, withdrawalBody, type CreatorBalance, type RailOperation, type Withdrawal } from '@/lib/market-money';
import { amountText, cardView, checkAmount, cleanAmount, methodText, quickPicks, withdrawalFor } from '@/lib/withdraw';

import { METHOD_HREF, useCardLine } from './MoneyCard';
import { useSums } from './parts';
import { SidePanel } from './SidePanel';

/**
 * Taking money out: how much, the fee and what arrives, where to, and when the next one
 * opens. Only the sums on the screen are sent (`expected_fee_paisa`): with another fee by
 * now the API moves nothing, the new sums are shown and the creator confirms again. Every
 * try of the same sums is one request (`request_key`), so a lost answer cannot send twice.
 */
export function WithdrawPanel({
  balance,
  method,
  onClose,
  onSent,
  onFollow,
}: {
  balance: CreatorBalance;
  method: string | null;
  onClose: () => void;
  /** The request is in; the page behind reads its figures again. */
  onSent: () => void;
  onFollow: () => void;
}) {
  const { t, locale, money, num, fullDay } = useSums();
  const lineOf = useCardLine();
  // The rate of today, until a `fee_changed` answer brings another one.
  const [bps, setBps] = useState(balance.payout_fee_bps ?? 0);
  const [typed, setTyped] = useState(() => amountText(balance.available_paisa));
  const [tried, setTried] = useState<Withdrawal | null>(null);
  const [changed, setChanged] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [sent, setSent] = useState<{ op: RailOperation; next: string | null } | null>(null);
  const done = useRef<HTMLHeadingElement>(null);
  // `busy` is seen only after the next paint: two clicks in one moment would be two requests.
  const going = useRef(false);

  // While this panel is open the balance can move (a parcel is delivered); the state of the
  // card may too. What was sent stays on the screen whatever comes after it.
  const view = cardView(balance, method !== null);
  const open = view.act === 'withdraw' || view.again;
  const amount = takaToPaisa(typed);
  const check = checkAmount(amount, balance);
  const asked = withdrawalFor(amount ?? 0, bps, '');
  const to = methodText(method, locale) ?? t('wd.yourMethod');
  const days = balance.cooldown_days ?? 0;
  const [openedAt] = useState(() => Date.now());
  const after = new Date(openedAt + days * 86_400_000).toISOString();

  useEffect(() => {
    if (sent) done.current?.focus();
  }, [sent]);

  async function send(event: FormEvent) {
    event.preventDefault();
    if (check !== 'ok' || going.current) return;
    going.current = true;
    // The same sums again are the same request; other sums are another one.
    const same = tried && tried.amount === asked.amount && tried.fee === asked.fee;
    const next = { ...asked, key: same ? tried.key : requestKey('pay') };
    setTried(next);
    setBusy(true);
    setError(null);
    setChanged(false);
    try {
      const op = await api.post<RailOperation>('/market/payout-requests', withdrawalBody(next));
      setSent({ op, next: days > 0 ? new Date(Date.parse(op.created_at) + days * 86_400_000).toISOString() : null });
      onSent();
    } catch (caught) {
      const fresh = feeChanged(caught, next);
      if (fresh) {
        setBps(fresh.bps);
        setChanged(true);
      } else setError(caught);
    } finally {
      going.current = false;
      setBusy(false);
    }
  }

  if (sent) {
    const net = sent.op.net_paisa ?? sent.op.amount_paisa - (sent.op.fee_paisa ?? 0);
    const target = methodText(sent.op.destination, locale) ?? to;
    return (
      <SidePanel
        title={t('wd.sentTitle')}
        onClose={onClose}
        foot={
          <button type="button" className="sf-btn sf-btn--main sf-btn--big" onClick={onFollow} data-testid="withdraw-follow">
            {t('wd.followThis')}
          </button>
        }
      >
        <div className="sf-sent" data-testid="withdraw-sent">
          <span className="sf-sent__mark" aria-hidden="true">
            <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round">
              <path d="M20 6 9 17l-5-5" />
            </svg>
          </span>
          <h3 ref={done} tabIndex={-1}>
            {t('wd.sent', { amount: money(net), to: target })}
          </h3>
          <p>{t('wd.sentNote')}</p>
          {sent.next ? <p>{t('wd.sentNext', { date: fullDay(sent.next) })}</p> : null}
        </div>
      </SidePanel>
    );
  }

  if (!open) {
    // Opened by a link while there is nothing to take out: the reason, not a form that fails.
    return (
      <SidePanel title={t('wd.title')} onClose={onClose}>
        <p className="sf-lead">{lineOf(balance, view.line)}</p>
      </SidePanel>
    );
  }

  const note =
    check === 'low'
      ? t('wd.tooLittle', { amount: money(balance.min_payout_paisa) })
      : check === 'high'
        ? t('wd.tooMuch', { amount: money(balance.available_paisa) })
        : check === 'empty'
          ? t('wd.notANumber')
          : t('wd.have', { amount: money(balance.available_paisa) });

  return (
    <SidePanel
      title={t('wd.title')}
      onClose={onClose}
      foot={
        <>
          <button type="submit" form="withdraw" className="sf-btn sf-btn--main sf-btn--big" disabled={busy || check !== 'ok'} data-testid="withdraw-send">
            {busy ? t('wd.sending') : t('wd.confirm', { amount: money(asked.amount) })}
          </button>
          {days > 0 ? <p className="sf-soft">{t('wd.after', { date: fullDay(after) })}</p> : null}
        </>
      }
    >
      <form id="withdraw" onSubmit={(event) => void send(event)} noValidate>
        <label className="sf-label" htmlFor="withdraw-amount">
          {t('wd.howMuch')}
        </label>
        <div className="sf-amount" data-bad={check !== 'ok' || undefined}>
          <span aria-hidden="true">৳</span>
          <input
            id="withdraw-amount"
            data-focus=""
            inputMode="decimal"
            autoComplete="off"
            enterKeyHint="done"
            value={num(typed)}
            aria-describedby="withdraw-note"
            aria-invalid={check !== 'ok' || undefined}
            onChange={(event) => {
              setTyped(cleanAmount(event.target.value));
              setError(null);
            }}
          />
        </div>
        <p id="withdraw-note" className="sf-note" data-bad={check !== 'ok' || undefined} aria-live="polite">
          {note}
        </p>
        <div className="sf-picks">
          {quickPicks(balance).map((pick) => (
            <button key={pick.all ? 'all' : pick.paisa} type="button" aria-pressed={amount === pick.paisa} onClick={() => setTyped(amountText(pick.paisa))}>
              {pick.all ? t('wd.all', { amount: money(pick.paisa) }) : money(pick.paisa)}
            </button>
          ))}
        </div>
      </form>

      <h3>{t('wd.sendTo')}</h3>
      <div className="sf-method">
        <MethodMark method={method} />
        <b className="sf-grow">{to}</b>
        <Link className="sf-link" href={METHOD_HREF}>
          {t('wd.change')}
        </Link>
      </div>

      {changed ? (
        <p className="notice notice--warn" role="alert" data-testid="withdraw-changed">
          {t('wd.feeChanged')}
        </p>
      ) : null}
      {error ? <ErrorState error={error} /> : null}
      <dl className="sf-sums" data-testid="withdraw-sums">
        <div>
          <dt>{t('wd.amount')}</dt>
          <dd>{money(asked.amount)}</dd>
        </div>
        <div>
          <dt>{bps > 0 ? t('wd.fee', { rate: pct(bps, locale) }) : t('wd.feeNone')}</dt>
          <dd>{money(asked.fee)}</dd>
        </div>
        <div data-total="">
          <dt>{t('wd.net')}</dt>
          <dd>{money(asked.net)}</dd>
        </div>
      </dl>
    </SidePanel>
  );
}

/** Two letters in the wallet's own colour; the name beside it says the same. */
export function MethodMark({ method }: { method: string | null }) {
  const kind = /^bkash/i.test(method ?? '') ? 'bkash' : /^nagad/i.test(method ?? '') ? 'nagad' : 'bank';
  return (
    <span className={`sf-mark sf-mark--${kind}`} aria-hidden="true">
      {kind === 'bkash' ? 'bK' : kind === 'nagad' ? 'N' : 'B'}
    </span>
  );
}
