'use client';

import { useState } from 'react';

import { fillFee, pct, taka, type FeeLocale } from '@/lib/fees';
import { bestPlan, breakEven, choosable, planMonth, planName, plansCopy, type Plan } from '@/lib/plans';

/**
 * Which plan is cheapest at a monthly value of creator deals: price + fee, from the Pricing Book.
 * It never recommends a plan that costs the seller more. Used on the workstation page (start =
 * the shop's last 30 days) and on ecomsbd.com/fees (start = ৳10,000, an example).
 */
export function PlanCalc({
  plans,
  locale,
  startPaisa,
  note,
  ui = { label: 'field', input: 'input', best: 'chip chip--good' },
}: {
  plans: Plan[];
  locale: FeeLocale;
  startPaisa: number;
  /** What the number it starts with is: the shop's own month, or an example. */
  note: string;
  /** Class names: the app's by default; the public site passes its own (it has no app CSS). */
  ui?: { label: string; input: string; best: string };
}) {
  const c = plansCopy[locale];
  const [text, setText] = useState(String(Math.round(startPaisa / 100)));
  const typed = Number(text.replace(/[,\s৳]/g, '').replace(/[০-৯]/g, (d) => String('০১২৩৪৫৬৭৮৯'.indexOf(d))));
  const deals = Number.isFinite(typed) && typed >= 0 ? Math.round(typed * 100) : 0;
  const list = choosable(plans);
  const best = bestPlan(list, deals);
  return (
    <div data-testid="plan-calc">
      <label className={ui.label} style={{ maxWidth: 260, display: 'grid', gap: 4 }}>
        <span>{c.calcLabel}</span>
        <input className={ui.input} inputMode="numeric" value={text} onChange={(event) => setText(event.target.value)} data-testid="plan-calc-input" />
        <small style={{ opacity: 0.75 }}>{note}</small>
      </label>
      <ul style={{ listStyle: 'none', padding: 0, margin: '8px 0', display: 'grid', gap: 6 }}>
        {list.map((plan) => {
          const total = planMonth(plan, deals);
          const chosen = best?.code === plan.code;
          return (
            <li key={plan.code} data-testid={`plan-calc-${plan.code}`} data-best={chosen ? 'true' : undefined} style={{ display: 'grid', gap: 2 }}>
              <span style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                <strong>{planName(plan, locale)}</strong>
                <span style={{ opacity: 0.75 }}>{pct(plan.seller_fee_bps, locale)}</span>
                {chosen ? <span className={ui.best}>{c.calcBest}</span> : null}
              </span>
              <span>
                {fillFee(c.calcMonth, {
                  price: plan.price_monthly_paisa ? taka(plan.price_monthly_paisa, locale) : c.freePrice,
                  fee: taka(total - plan.price_monthly_paisa, locale),
                  total: taka(total, locale),
                })}
              </span>
            </li>
          );
        })}
      </ul>
      {list.slice(1).map((plan, index) => {
        const from = breakEven(list[index]!, plan);
        return from === null ? null : (
          <p key={plan.code} style={{ margin: '2px 0', opacity: 0.75 }}>
            {fillFee(c.breakEven, { name: planName(plan, locale), amount: taka(Math.ceil(from / 100) * 100, locale) })}
          </p>
        );
      })}
    </div>
  );
}
