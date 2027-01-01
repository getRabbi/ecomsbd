'use client';

import { useState } from 'react';

import { OnlineCheckout } from '@/components/fees/OnlineCheckout';
import { ErrorState } from '@/components/ui';
import { ApiError, api } from '@/lib/api';
import { count, feesCopy, fillFee, taka } from '@/lib/fees';
import { cleanTrx, isBdMobile, isTrx, methodKey, refusalKey } from '@/lib/manual-payment';
import { formatDate } from '@/lib/money';
import { onlineCopy } from '@/lib/online-pay';
import { paidTime, planName, plansCopy, type Plan, type PlanOptions } from '@/lib/plans';
import { useSession } from '@/lib/session';

type Period = 'MONTHLY' | 'YEARLY';

const payTitle = (plan: Plan, period: Period, locale: 'en' | 'bn') =>
  fillFee(plansCopy[locale].payTitle, { name: planName(plan, locale), period: period === 'YEARLY' ? plansCopy[locale].yearly : plansCopy[locale].monthly });

/** Until when the plan runs, and whether it goes on by itself. */
export function CurrentLine({ options }: { options: PlanOptions }) {
  const { locale } = useSession();
  const c = plansCopy[locale];
  const { current } = options;
  if (current.plan === 'free' || !current.period_end) return null;
  const date = formatDate(current.period_end, { locale });
  return (
    <div style={{ marginTop: 10 }} data-testid="plan-current">
      <p style={{ margin: 0 }}>{fillFee(current.trial ? c.trialEnds : c.ends, { date })}</p>
      {current.grace_until && new Date(current.period_end) < new Date() ? <p className="field__error">{fillFee(c.grace, { date: formatDate(current.grace_until, { locale }) })}</p> : null}
      {!current.trial && current.source === 'manual_admin' ? <p className="card__hint">{fillFee(c.noRenew, { date })}</p> : null}
    </div>
  );
}

/** Online first where it is open; sending the money and a TrxID beside it, or alone. */
export function PayPlan({ plan, period, options, onPaid }: { plan: Plan; period: Period; options: PlanOptions; onPaid: () => void }) {
  const { locale } = useSession();
  const c = plansCopy[locale];
  const online = options.online?.available ? options.online : null;
  const byTrx = options.available ? <TrxPlan plan={plan} period={period} options={options} onPaid={onPaid} /> : null;
  const time = <PaidTime plan={plan} period={period} options={options} />;
  if (!online) return byTrx ? <>{time}{byTrx}</> : <p className="card__hint">{c.payOff}</p>;
  const o = onlineCopy[locale];
  return (
    <>
      {time}
      <OnlineCheckout
        purchase={{ plan_code: plan.code, period }}
        item={planName(plan, locale)}
        detail={period === 'YEARLY' ? o.year : o.month}
        totalPaisa={period === 'YEARLY' ? plan.price_yearly_paisa : plan.price_monthly_paisa}
        offer={online}
      />
      {byTrx ? (
        <details className="onlinepay__other">
          <summary>{o.orManual}</summary>
          {byTrx}
        </details>
      ) : null}
    </>
  );
}

/** Said before the money, whichever way it is paid: what happens to the days left, and the new end. */
function PaidTime({ plan, period, options }: { plan: Plan; period: Period; options: PlanOptions }) {
  const { locale } = useSession();
  const time = paidTime(options.current, plan.code, period === 'YEARLY' ? 12 : 1, new Date());
  const from = options.plans.find((item) => item.code === options.current.plan);
  if (!time || !from) return null;
  return (
    <p className="notice" data-testid="plan-time">
      {fillFee(plansCopy[locale][time.say], {
        left: count(time.left, locale),
        from: planName(from, locale),
        days: count(time.days, locale),
        name: planName(plan, locale),
        date: formatDate(time.end, { locale }),
      })}
    </p>
  );
}

/** bKash / Nagad with a TrxID, as for packs: a person checks it, then the plan starts. */
function TrxPlan({ plan, period, options, onPaid }: { plan: Plan; period: Period; options: PlanOptions; onPaid: () => void }) {
  const { t, locale } = useSession();
  const c = plansCopy[locale];
  const methods = [...new Set(options.accounts.map((account) => account.method))];
  const [method, setMethod] = useState(methods[0] ?? 'BKASH');
  const [payer, setPayer] = useState('');
  const [trx, setTrx] = useState('');
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const price = period === 'YEARLY' ? plan.price_yearly_paisa : plan.price_monthly_paisa;
  const refusal = error instanceof ApiError ? refusalKey(error.details) : null;
  const payerOk = isBdMobile(payer);
  const trxOk = isTrx(trx);

  async function pay() {
    setChecked(true);
    if (!payerOk || !trxOk) return;
    setBusy(true);
    setError(null);
    try {
      await api.post('/billing/plans/pay', { plan_code: plan.code, period, method, payer_number: payer.trim(), trx_id: cleanTrx(trx) });
      setSent(true);
      setTrx('');
      setChecked(false);
      onPaid();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="notice" style={{ display: 'grid', gap: 8, marginTop: 12 }} data-testid="plan-pay-form">
      <strong>{payTitle(plan, period, locale)}</strong>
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
          {options.accounts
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
      <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void pay()} data-testid="plan-pay-send">
        {feesCopy[locale].pay}
      </button>
    </div>
  );
}
