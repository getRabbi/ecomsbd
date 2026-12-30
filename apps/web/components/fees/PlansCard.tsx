'use client';

import { useState } from 'react';

import { OnlineCheckout } from '@/components/fees/OnlineCheckout';
import { PhoneUnlock } from '@/components/fees/PhoneUnlock';
import { PlanCalc } from '@/components/fees/PlanCalc';
import { ErrorState, LoadingBlock } from '@/components/ui';
import { ApiError, api } from '@/lib/api';
import { count, feesCopy, fillFee, pct, taka } from '@/lib/fees';
import { cleanTrx, isBdMobile, isTrx, methodKey, refusalKey } from '@/lib/manual-payment';
import { formatDate } from '@/lib/money';
import { onlineCopy, showForm } from '@/lib/online-pay';
import { CALC_DEFAULT_PAISA, choosable, paidTime, planName, plansCopy, type Plan, type PlanOptions } from '@/lib/plans';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

type Period = 'MONTHLY' | 'YEARLY';

/**
 * Plans on the workstation page (PLANS_PROMPT.md Q3): Free, Growth and Pro from the Pricing
 * Book, the shop's plan and its end, the yearly toggle, the Growth trial (phone proved first),
 * the calculator and, on the web, paying online or with a bKash / Nagad TrxID. The Play build is told
 * "Subscribe on web" with no link: it never sends anyone to an outside payment.
 */
export function PlansCard({ renews = false, onChanged }: { /** From the shop's balance. */ renews?: boolean; onChanged?: () => void }) {
  const { locale } = useSession();
  const c = plansCopy[locale];
  const answer = useApi<PlanOptions>('/billing/plan-options');
  const [period, setPeriod] = useState<Period>('MONTHLY');
  const [paying, setPaying] = useState<Plan | null>(null);
  const [busy, setBusy] = useState(false);
  const [started, setStarted] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const data = answer.data;

  function changed() {
    answer.reload();
    onChanged?.();
  }
  /** The form opens below the plans: it is brought into view, for the eyes and a screen reader. */
  function pick(plan: Plan) {
    setPaying(plan);
    showForm('plan-pay');
  }
  async function startTrial() {
    setBusy(true);
    setError(null);
    try {
      await api.post('/billing/plans/trial', {});
      setStarted(true);
      changed();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" id="plans" data-testid="plans">
      <div className="card__body">
        <h2 className="card__title">{c.plansTitle}</h2>
        <p className="card__hint">{c.plansIntro}</p>
        {answer.error ? <ErrorState error={answer.error} onRetry={answer.reload} /> : null}
        {!data && !answer.error ? <LoadingBlock rows={3} columns={3} /> : null}
        {data ? (
          <>
            <div role="radiogroup" aria-label={c.plansTitle} style={{ display: 'flex', gap: 12, margin: '8px 0' }}>
              {(['MONTHLY', 'YEARLY'] as const).map((value) => (
                <label className="choice" key={value}>
                  <input type="radio" name="plan-period" checked={period === value} onChange={() => setPeriod(value)} data-testid={`plan-period-${value}`} />{' '}
                  {value === 'MONTHLY' ? c.monthly : c.yearly}
                </label>
              ))}
            </div>
            <div className="grid3" style={{ display: 'grid', gap: 12, gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))' }}>
              {choosable(data.plans).map((plan) => (
                <PlanTile key={plan.code} plan={plan} options={data} period={period} onPay={() => pick(plan)} />
              ))}
            </div>
            <CurrentLine options={data} renews={renews} />
            <Trial options={data} busy={busy} started={started} onStart={() => void startTrial()} onVerified={changed} />
            {error ? <ErrorState error={error} /> : null}
            <div id="plan-pay" tabIndex={-1} role="region" aria-label={paying ? payTitle(paying, period, locale) : undefined} hidden={!paying}>
              {paying ? <PayPlan key={`${paying.code}-${period}`} plan={paying} period={period} options={data} onPaid={changed} /> : null}
            </div>
            <h3 className="card__title" style={{ marginTop: 16 }}>
              {c.calcTitle}
            </h3>
            <PlanCalc plans={data.plans} locale={locale} startPaisa={data.deal_value_30d_paisa || CALC_DEFAULT_PAISA} note={data.deal_value_30d_paisa ? c.calcYours : c.calcExample} />
          </>
        ) : null}
      </div>
    </section>
  );
}

const payTitle = (plan: Plan, period: Period, locale: 'en' | 'bn') =>
  fillFee(plansCopy[locale].payTitle, { name: planName(plan, locale), period: period === 'YEARLY' ? plansCopy[locale].yearly : plansCopy[locale].monthly });

function PlanTile({ plan, options, period, onPay }: { plan: Plan; options: PlanOptions; period: Period; onPay: () => void }) {
  const { locale } = useSession();
  const c = plansCopy[locale];
  const n = (value: number) => count(value, locale);
  const mine = options.current.plan === plan.code;
  const current = options.plans.find((item) => item.code === options.current.plan);
  const price = period === 'YEARLY' ? plan.price_yearly_paisa : plan.price_monthly_paisa;
  // Two ways to pay, each with its own switch: either one is enough.
  const open = options.available || options.online?.available === true;
  // Google Play and bKash renew their own plans; paying here as well would be paying twice.
  const renewsElsewhere = mine && options.current.source !== 'manual_admin' && !options.current.trial;
  return (
    <article className="stat" style={{ alignContent: 'start', border: mine ? '2px solid var(--brand)' : undefined, borderRadius: 12, padding: 12 }} data-testid={`plan-${plan.code}`}>
      <strong>{planName(plan, locale)}</strong>
      <span className="stat__value">{price ? fillFee(period === 'YEARLY' ? c.perYear : c.perMonth, { price: taka(price, locale) }) : c.freePrice}</span>
      <span>{fillFee(c.fee, { rate: pct(plan.seller_fee_bps, locale) })}</span>
      <span className="card__hint">{fillFee(c.sms, { n: n(plan.sms_segments) })}</span>
      <Perk text={fillFee(c.calls, { n: n(plan.auto_calls) })} on={options.features?.auto_calls !== false} why={c.callsSoon} soon={c.soon} />
      <Perk text={fillFee(c.ai, { n: n(plan.ai_parse_monthly) })} on={options.features?.ai_parse !== false} why={c.aiSoon} soon={c.soon} />
      {plan.priority_support ? <span className="card__hint">{c.priority}</span> : null}
      {mine ? <span className="chip chip--good">{c.yours}</span> : null}
      {plan.code === 'free' || renewsElsewhere ? null : options.pay_with === 'TRX_ID' ? (
        <>
          <button
            type="button"
            className="btn btn--primary btn--sm"
            disabled={!open}
            aria-describedby={open ? undefined : `plan-off-${plan.code}`}
            onClick={onPay}
            data-testid={`plan-pay-${plan.code}`}
          >
            {mine ? (options.current.trial ? c.keepTrial : c.renew) : !current || plan.price_monthly_paisa > current.price_monthly_paisa ? c.upgrade : c.change}
          </button>
          {open ? null : (
            <span className="card__hint" id={`plan-off-${plan.code}`} data-testid="plan-pay-off">
              {c.payOff}
            </span>
          )}
        </>
      ) : mine ? null : (
        // The Play build: no link, no outside payment (Google Play policy).
        <span className="card__hint" data-testid="plan-web-only">
          <strong>{c.webOnly}</strong> — {c.webOnlyHint}
        </span>
      )}
    </article>
  );
}

/** One line of a plan; one that does not run for this shop yet is grey, "Soon", and says why. */
function Perk({ text, on, why, soon }: { text: string; on: boolean; why: string; soon: string }) {
  if (on) return <span className="card__hint">{text}</span>;
  return (
    <span className="card__hint" data-testid="plan-soon">
      {text} <span className="chip chip--neutral">{soon}</span>
      <br />
      <small>{why}</small>
    </span>
  );
}

function CurrentLine({ options, renews }: { options: PlanOptions; renews: boolean }) {
  const { locale } = useSession();
  const c = plansCopy[locale];
  const { current } = options;
  if (current.plan === 'free' || !current.period_end) return null;
  const date = formatDate(current.period_end, { locale });
  return (
    <div style={{ marginTop: 10 }} data-testid="plan-current">
      <p style={{ margin: 0 }}>{fillFee(current.trial ? c.trialEnds : c.ends, { date })}</p>
      {current.grace_until && new Date(current.period_end) < new Date() ? <p className="field__error">{fillFee(c.grace, { date: formatDate(current.grace_until, { locale }) })}</p> : null}
      {!current.trial && current.source === 'manual_admin' ? <p className="card__hint">{fillFee(renews ? c.renewsFromBalance : c.noRenew, { date })}</p> : null}
    </div>
  );
}

function Trial({ options, busy, started, onStart, onVerified }: { options: PlanOptions; busy: boolean; started: boolean; onStart: () => void; onVerified: () => void }) {
  const { locale } = useSession();
  const c = plansCopy[locale];
  const plan = options.plans.find((item) => item.code === options.trial.plan);
  if (started) return <p role="status">{c.trialStarted}</p>;
  if (!plan || !options.trial.days || options.trial.reason === 'NO_TRIAL' || options.trial.reason === 'ON_PLAN') return null;
  const label = fillFee(c.trial, { name: planName(plan, locale), days: count(options.trial.days, locale) });
  if (options.trial.reason === 'USED') return <p className="card__hint">{c.trialUsed}</p>;
  if (options.trial.reason === 'PHONE') {
    return (
      <>
        <p className="card__hint" style={{ marginBottom: 0 }}>
          {c.trialPhone}
        </p>
        <PhoneUnlock offer={{ name_en: label, name_bn: label }} onDone={onVerified} />
      </>
    );
  }
  return (
    <button type="button" className="btn" style={{ marginTop: 10 }} disabled={busy || !options.trial.available} onClick={onStart} data-testid="plan-trial">
      {label}
    </button>
  );
}

/** Online first where it is open; sending the money and a TrxID beside it, or alone. */
function PayPlan({ plan, period, options, onPaid }: { plan: Plan; period: Period; options: PlanOptions; onPaid: () => void }) {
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
