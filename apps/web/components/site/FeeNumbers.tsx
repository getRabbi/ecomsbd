'use client';

import { PlanCalc } from '@/components/fees/PlanCalc';
import { count, pct, taka } from '@/lib/fees';
import { CALC_DEFAULT_PAISA, choosable, planName, plansCopy, type Plan } from '@/lib/plans';

import { longDay, usePrices } from './prices';
import s from './site.module.css';

/** The parts of `/fees` that are mostly numbers. All of them read `usePrices()`. */

type Words<K extends string> = Record<K, string>;

const say = (text: string, values: Record<string, string>) => text.replace(/\{(\w+)\}/g, (_all, key: string) => values[key] ?? '');

/** Free, Growth and Pro side by side, and the calculator; only Free's line when there are no plans. */
export function PlanTable({ t }: { t: Words<'plan' | 'month' | 'year' | 'fee' | 'sms' | 'calls' | 'ai' | 'priority' | 'trial' | 'free' | 'yes' | 'no' | 'calcTitle' | 'calcLead' | 'next'> }) {
  const { locale, book } = usePrices();
  const plans = choosable(book.pricing?.plans ?? []);
  if (plans.length < 2) return null;
  const rows: [string, (plan: Plan) => string][] = [
    [t.month, (plan) => (plan.price_monthly_paisa ? taka(plan.price_monthly_paisa, locale) : t.free)],
    [t.year, (plan) => (plan.price_yearly_paisa ? taka(plan.price_yearly_paisa, locale) : t.free)],
    [t.fee, (plan) => pct(plan.seller_fee_bps, locale)],
    [t.sms, (plan) => count(plan.sms_segments, locale)],
    [t.calls, (plan) => count(plan.auto_calls, locale)],
    [t.ai, (plan) => count(plan.ai_parse_monthly, locale)],
    [t.priority, (plan) => (plan.priority_support ? t.yes : t.no)],
  ];
  const later = (code: string) => book.next?.plans.find((plan) => plan.code === code)?.seller_fee_bps;
  const [free, growth, pro] = ['free', 'starter', 'pro'].map(later);
  return (
    <>
      <div style={{ overflowX: 'auto' }}>
        <table className={s.table} data-testid="fees-plans">
          <thead>
            <tr>
              <th scope="col">{t.plan}</th>
              {plans.map((plan) => (
                <th scope="col" key={plan.code}>
                  {planName(plan, locale)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(([label, value]) => (
              <tr key={label}>
                <th scope="row">{label}</th>
                {plans.map((plan) => (
                  <td key={plan.code}>{value(plan)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {plans
        .filter((plan) => plan.trial_days)
        .map((plan) => (
          <p className={s.body} key={plan.code}>
            {planName(plan, locale)}: {say(t.trial, { n: count(plan.trial_days, locale) })}
          </p>
        ))}
      {book.next && free !== undefined && growth !== undefined && pro !== undefined ? (
        <p className={s.body} data-testid="fees-next">
          {say(t.next, { date: longDay(book.next.effective_from, locale), free: pct(free, locale), growth: pct(growth, locale), pro: pct(pro, locale) })}
        </p>
      ) : null}
      <h3 className={s.h3}>{t.calcTitle}</h3>
      <p className={s.body}>{t.calcLead}</p>
      <PlanCalc plans={plans} locale={locale} startPaisa={CALC_DEFAULT_PAISA} note={plansCopy[locale].calcSample} ui={{ label: s.planCalcLabel!, input: s.planCalcInput!, best: s.chip! }} />
    </>
  );
}

/** The Pricing Book gives the bonus for each ৳1,000 of creator deals. */
const BONUS_STEP_TAKA = 1000;

/** What every shop has for free; SMS and calls as the Pricing Book says. */
export function FreeList({ t }: { t: Words<'unlimited' | 'orders' | 'couriers' | 'team' | 'reports' | 'sms' | 'calls' | 'freeNow' | 'monthly' | 'bonus'> }) {
  const { locale, book } = usePrices();
  if (!book.pricing) return null;
  const { benefits, ad_bonus: bonus } = book.pricing;
  const messages = (units: number) => (benefits.metered ? say(t.monthly, { n: count(units, locale) }) : t.freeNow);
  const rows: [string, string][] = [
    [t.orders, t.unlimited],
    [t.couriers, t.unlimited],
    [t.team, t.unlimited],
    [t.reports, t.unlimited],
    [t.sms, messages(benefits.sms_segments)],
    [t.calls, messages(benefits.auto_calls)],
  ];
  return (
    <>
      <dl className={`${s.planRows} ${s.explainCard}`}>
        {rows.map(([name, value]) => (
          <div className={s.planRow} key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {benefits.metered ? (
        <p className={s.body}>
          {say(t.bonus, { step: count(BONUS_STEP_TAKA, locale), sms: count(bonus.sms_per_1000, locale), calls: count(bonus.calls_per_1000, locale) })}
        </p>
      ) : null}
    </>
  );
}

/** The packs on sale. */
export function PackTable({ t }: { t: Words<'pack' | 'units' | 'price'> }) {
  const { locale, book } = usePrices();
  return (
    <div style={{ overflowX: 'auto' }}>
      <table className={s.table} data-testid="fees-packs">
        <thead>
          <tr>
            <th scope="col">{t.pack}</th>
            <th scope="col">{t.units}</th>
            <th scope="col">{t.price}</th>
          </tr>
        </thead>
        <tbody>
          {(book.pricing?.packs ?? []).map((pack) => (
            <tr key={pack.code}>
              <td>{locale === 'bn' ? pack.name_bn : pack.name_en}</td>
              <td>{count(pack.units, locale)}</td>
              <td>{taka(pack.price_paisa, locale)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
