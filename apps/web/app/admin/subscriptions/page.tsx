'use client';

import { useState } from 'react';

import { Problem, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { GiveCredit } from '@/components/admin/GiveCredit';
import { TrialStats } from '@/components/admin/TrialStats';
import { LogoLoader } from '@/components/Loader';
import { PLAN_NAMES, taka, when, type PlanCode } from '@/lib/admin-promos';

/**
 * Plans (PLANS_PROMPT.md Q2): the three numbers to watch, the Growth trial, and every shop on
 * Growth or Pro with its channel, period end and state. A row can give that shop SMS or calls.
 */

type Row = {
  id: string;
  tenant_id: string;
  shop_name: string | null;
  plan: Exclude<PlanCode, 'free'>;
  status: string;
  current: boolean;
  channel: 'WEB' | 'PLAY';
  period_end: string | null;
  grace_until: string | null;
  cancel_at_period_end: boolean;
};

type Numbers = {
  active_sellers: number;
  on_paid_plan: Record<string, number>;
  paid_share_pct: number | null;
  shops_on_plan: Record<string, number>;
  churn_30d: Record<string, { at_start: number; ended: number; pct: number | null }>;
  ad_value: { shops: number; before_paisa: number | null; after_paisa: number | null; change_pct: number | null; target_pct: number };
};

const STATE = { TRIAL: 'chip chip--warn', ACTIVE: 'chip chip--good', GRACE: 'chip chip--warn', CANCEL_AT_PERIOD_END: 'chip chip--neutral' } as Record<string, string>;
const pct = (value: number | null) => (value === null ? '—' : `${value} %`);

export default function SubscriptionsPage() {
  const admin = useAdmin();
  const [plan, setPlan] = useState<'' | 'starter' | 'pro'>('');
  const { data, error } = useAdminData<{ items: Row[] }>(`/plans/subscriptions${plan ? `?plan=${plan}` : ''}`);
  const [giving, setGiving] = useState<Row | null>(null);
  const canGive = admin.can('admin.billing_grant');
  return (
    <>
      <header className="admin__head">
        <h1>Plans</h1>
      </header>
      <CeoNumbers />
      <TrialStats />
      <section className="card card__body">
        <h2>Shops on a plan</h2>
        <div className="admin__row" role="radiogroup" aria-label="Plan">
          {(['', 'starter', 'pro'] as const).map((code) => (
            <label className="choice" key={code || 'all'}>
              <input type="radio" name="plan" checked={plan === code} onChange={() => setPlan(code)} /> {code ? PLAN_NAMES[code] : 'Growth and Pro'}
            </label>
          ))}
        </div>
        {!data ? (
          error ? <Problem text={error} /> : <LogoLoader label="Loading…" />
        ) : data.items.length === 0 ? (
          <p className="card__hint">No shop is on a plan yet.</p>
        ) : (
          <div className="tablewrap">
            <table className="table" data-testid="subscriptions">
              <thead>
                <tr>
                  <th>Shop</th>
                  <th>Plan</th>
                  <th>Paid on</th>
                  <th>Ends</th>
                  <th>State</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {data.items.map((row) => (
                  <tr key={row.id}>
                    <td className="admin__wrap">
                      {row.shop_name ?? '—'}
                      <div className="table__sub">{row.tenant_id}</div>
                    </td>
                    <td>{PLAN_NAMES[row.plan]}</td>
                    <td>{row.channel === 'PLAY' ? 'Google Play' : 'Web'}</td>
                    <td>
                      {when(row.period_end)}
                      {row.grace_until ? <div className="table__sub">grace to {when(row.grace_until)}</div> : null}
                    </td>
                    <td>
                      <span className={STATE[row.status] ?? 'chip chip--neutral'}>{row.status.toLowerCase().replace(/_/g, ' ')}</span>
                      {row.current ? null : <div className="table__sub">ended</div>}
                    </td>
                    <td>
                      {canGive ? (
                        <button type="button" className="btn btn--ghost btn--sm" onClick={() => setGiving(row)} data-testid="subscription-give">
                          Give SMS or calls
                        </button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {giving ? <GiveCredit key={giving.tenant_id} shop={giving.tenant_id} name={giving.shop_name} /> : null}
    </>
  );
}

/** Part 1 §1.4: the plan share of active sellers, churn per plan, ad value before and after. */
function CeoNumbers() {
  const { data, error } = useAdminData<Numbers>('/plans/numbers');
  if (!data) return error ? <Problem text={error} /> : <LogoLoader label="Loading…" />;
  const ad = data.ad_value;
  const below = ad.change_pct !== null && ad.change_pct < ad.target_pct;
  return (
    <section className="card card__body" data-testid="plans-numbers">
      <h2>Three numbers to watch</h2>
      <div className="admin__tiles">
        <div className="stat">
          <span className="card__hint">Active sellers on a plan</span>
          <span className="stat__value">{pct(data.paid_share_pct)}</span>
          <span className="card__hint">
            {data.on_paid_plan.starter ?? 0} Growth, {data.on_paid_plan.pro ?? 0} Pro of {data.active_sellers} with a deal in 30 days
          </span>
        </div>
        {(['starter', 'pro'] as const).map((code) => (
          <div className="stat" key={code}>
            <span className="card__hint">{PLAN_NAMES[code]} churn, 30 days</span>
            <span className="stat__value">{pct(data.churn_30d[code]?.pct ?? null)}</span>
            <span className="card__hint">
              {data.churn_30d[code]?.ended ?? 0} of {data.churn_30d[code]?.at_start ?? 0} ended · {data.shops_on_plan[code] ?? 0} on it now
            </span>
          </div>
        ))}
        <div className="stat">
          <span className="card__hint">Ad value per shop, 90 days after a plan</span>
          <span className="stat__value">{ad.change_pct === null ? '—' : `${ad.change_pct > 0 ? '+' : ''}${ad.change_pct} %`}</span>
          <span className="card__hint">
            {ad.shops ? `${taka(ad.before_paisa)} before, ${taka(ad.after_paisa)} after (${ad.shops} shops)` : 'No shop has 90 days on a plan yet'}
          </span>
        </div>
      </div>
      {below ? (
        <p className="field__hint field__hint--warn">Under +{ad.target_pct} % after 90 days: the plan is to raise Growth&apos;s fee to 8 % in the Pricing Book, with notice.</p>
      ) : null}
    </section>
  );
}
