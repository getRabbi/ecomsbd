'use client';

import { useId, useState } from 'react';

import { OnlineCheckout } from '@/components/fees/OnlineCheckout';
import { TrxForm } from '@/components/fees/TrxForm';
import { Card, Chip, ErrorState } from '@/components/ui';
import { ApiError, api } from '@/lib/api';
import { fillFee, taka } from '@/lib/fees';
import type { ManualPaymentSubmission } from '@/lib/manual-payment';
import { formatDate } from '@/lib/money';
import { onlineCopy, showForm } from '@/lib/online-pay';
import { useSession } from '@/lib/session';
import { amountOk, balanceCopy, canAdd, entryName, mostPaisa, quickAmounts, renewalSays, renewalWarns, typedPaisa, type AutoPeriod, type ShopBalance } from '@/lib/shop-balance';
import { useApi } from '@/lib/useApi';

/**
 * Money the shop keeps with ecomsbd, and "renew my plan by itself" from it (web only). The
 * owner says yes to one length and one price; the server takes nothing else, and turning it off
 * always works.
 */
export function BalanceCard({ view, onChanged }: { view: ShopBalance; onChanged: () => void }) {
  const { locale } = useSession();
  const c = balanceCopy[locale];
  const [adding, setAdding] = useState(false);
  const payments = useApi<ManualPaymentSubmission[]>('/billing/manual-payments');
  const waiting = (payments.data ?? []).filter((row) => row.purpose === 'BALANCE' && row.state === 'SUBMITTED');

  return (
    <Card title={c.title} hint={c.intro}>
      <div id="balance" data-testid="balance">
        <p style={{ margin: 0 }}>
          <span className="card__hint">{c.now}</span>
          <br />
          <span className="stat__value" data-testid="balance-now">
            {taka(view.balance_paisa, locale)}
          </span>
        </p>
        {waiting.map((row) => (
          <p className="card__hint" key={row.id} data-testid="balance-waiting">
            {taka(row.amount.amount_paisa, locale)} · {row.trx_id} <Chip label={c.waiting} tone="warn" />
          </p>
        ))}
        {canAdd(view) && !adding ? (
          <button
            type="button"
            className="btn btn--primary"
            style={{ marginTop: 10 }}
            data-testid="balance-add"
            onClick={() => {
              setAdding(true);
              showForm('balance-add');
            }}
          >
            {c.add}
          </button>
        ) : null}
        {canAdd(view) || !view.enabled ? null : <p className="card__hint">{mostPaisa(view) < view.min_top_up_paisa ? c.full : c.closed}</p>}
        {canAdd(view) && adding ? (
          <div id="balance-add" tabIndex={-1}>
            <AddMoney
              view={view}
              onSent={() => {
                payments.reload();
                onChanged();
              }}
            />
          </div>
        ) : null}
        <AutoRenew view={view} onChanged={onChanged} />
        {view.entries.length ? (
          <details style={{ marginTop: 16 }} data-testid="balance-entries">
            <summary>{c.history}</summary>
            <ul className="onlinepay__rows">
              {view.entries.map((entry) => (
                <li key={entry.id}>
                  <span>{entryName(entry, locale)}</span>
                  <strong>
                    {entry.amount_paisa < 0 ? '−' : '+'}
                    {taka(Math.abs(entry.amount_paisa), locale)}
                  </strong>
                  <span className="card__hint">{formatDate(entry.created_at, { locale })}</span>
                  <span className="card__hint">{fillFee(c.after, { amount: taka(entry.balance_after_paisa, locale) })}</span>
                </li>
              ))}
            </ul>
          </details>
        ) : null}
      </div>
    </Card>
  );
}

function AddMoney({ view, onSent }: { view: ShopBalance; onSent: () => void }) {
  const { locale } = useSession();
  const c = balanceCopy[locale];
  const id = useId();
  const quick = quickAmounts(view);
  const [typed, setTyped] = useState(quick[0] ? String(quick[0] / 100) : '');
  const [sent, setSent] = useState(false);
  const paisa = typedPaisa(typed);
  const ok = amountOk(view, paisa);
  const byTrx =
    view.accounts.length && ok ? (
      <>
        <TrxForm
          accounts={view.accounts}
          path="/billing/balance/top-up"
          purchase={{ amount_paisa: paisa }}
          sendTo={fillFee(c.sendTo, { amount: taka(paisa, locale) })}
          action={c.send}
          onSent={() => {
            setSent(true);
            onSent();
          }}
        />
        {sent ? <p role="status">{c.sent}</p> : null}
      </>
    ) : null;
  return (
    <>
      <fieldset style={{ border: 0, padding: 0, margin: '14px 0' }}>
        <legend className="field__label">{c.addTitle}</legend>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', margin: '6px 0' }}>
          {quick.map((amount) => (
            <button type="button" className="btn btn--sm" key={amount} aria-pressed={paisa === amount} onClick={() => setTyped(String(amount / 100))} data-testid="balance-quick">
              {taka(amount, locale)}
            </button>
          ))}
        </div>
        <label className="field" style={{ maxWidth: 240 }}>
          <span className="field__label">{c.amount}</span>
          <input className="input" inputMode="numeric" value={typed} aria-invalid={!ok} aria-describedby={`${id}-limits`} onChange={(event) => setTyped(event.target.value)} data-testid="balance-amount" />
          <span className={ok || !typed ? 'field__hint' : 'field__error'} id={`${id}-limits`}>
            {fillFee(c.limits, { least: taka(view.min_top_up_paisa, locale), most: taka(mostPaisa(view), locale) })}
          </span>
        </label>
      </fieldset>
      {view.online.available && ok ? (
        <OnlineCheckout key={paisa} purchase={{ top_up_paisa: paisa }} item={c.item} detail={c.detail} totalPaisa={paisa} offer={view.online} once={c.once} agree={c.agree} />
      ) : null}
      {view.online.available && byTrx ? (
        <details className="onlinepay__other">
          <summary>{onlineCopy[locale].orManual}</summary>
          {byTrx}
        </details>
      ) : (
        byTrx
      )}
    </>
  );
}

function AutoRenew({ view, onChanged }: { view: ShopBalance; onChanged: () => void }) {
  const { locale } = useSession();
  const c = balanceCopy[locale];
  const [period, setPeriod] = useState<AutoPeriod>(view.auto_period ?? 'MONTHLY');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [stopped, setStopped] = useState(false);
  const { plan, next_renewal: next } = view;
  const says = renewalSays(view);
  if (!says && !view.enabled) return null;

  async function set(body: Record<string, unknown>) {
    setBusy(true);
    setError(null);
    try {
      await api.put('/billing/balance/auto-renew', body);
      setStopped(body.on === false);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
      onChanged(); // Also after a refusal: the price shown here may be the old one.
    }
  }

  const name = plan ? (locale === 'bn' ? plan.name_bn : plan.name_en) : '';
  const date = plan ? formatDate(plan.ends_at, { locale }) : '';
  const price = plan ? (period === 'YEARLY' ? plan.price_yearly_paisa : plan.price_monthly_paisa) : 0;
  const changed = error instanceof ApiError && error.details?.code === 'PRICE_CHANGED';
  const choose = plan && view.enabled && (says === null || says === 'confirm');
  return (
    <section style={{ marginTop: 18 }} data-testid="auto-renew">
      <h3 className="card__title">{c.autoTitle}</h3>
      {says ? (
        <p className={renewalWarns(view, new Date()) ? 'field__error' : 'notice'} data-testid="auto-state">
          {fillFee(c[says], { name, date, price: taka(next?.amount_paisa ?? 0, locale), short: taka(next?.short_paisa ?? 0, locale) })}
        </p>
      ) : null}
      {!says && !plan ? <p className="card__hint">{c.autoNone}</p> : null}
      {choose ? (
        <>
          <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
            <legend className="field__label">{c.autoHow}</legend>
            {(['MONTHLY', 'YEARLY'] as const).map((value) => (
              <label className="choice" key={value}>
                <input type="radio" name="auto-period" checked={period === value} onChange={() => setPeriod(value)} data-testid={`auto-${value}`} />{' '}
                {fillFee(value === 'YEARLY' ? c.year : c.month, { price: taka(value === 'YEARLY' ? plan.price_yearly_paisa : plan.price_monthly_paisa, locale) })}
              </label>
            ))}
          </fieldset>
          <p data-testid="auto-terms">{fillFee(c.autoYes, { date, name, price: taka(price, locale), length: period === 'YEARLY' ? c.lengthYear : c.lengthMonth })}</p>
        </>
      ) : null}
      <div aria-live="polite">
        {changed ? <p className="field__error">{c.priceChanged}</p> : error ? <ErrorState error={error} /> : null}
        {stopped && !says ? <p>{c.offDone}</p> : null}
      </div>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {choose ? (
          <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void set({ on: true, period, expected_price_paisa: price })} data-testid="auto-on">
            {c.autoOn}
          </button>
        ) : null}
        {says ? (
          <button type="button" className="btn" disabled={busy} onClick={() => void set({ on: false })} data-testid="auto-off">
            {c.autoOff}
          </button>
        ) : null}
      </div>
    </section>
  );
}
