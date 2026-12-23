'use client';

import Link from 'next/link';
import { useParams } from 'next/navigation';
import { useState } from 'react';

import { Problem, problem, save, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { MathPanel, PromotionForm } from '@/components/admin/PromotionForm';
import { Budget, Moves, PaybackChart, StatusChip, Uses } from '@/components/admin/PromotionParts';
import { LogoLoader } from '@/components/Loader';
import {
  runwayDays,
  taka,
  toCsv,
  when,
  type Economics,
  type Lift,
  type PromotionRow,
  type PromotionStats,
  type PromotionUse,
} from '@/lib/admin-promos';

/** Fees program P5: one promotion: cost, what came back, the measured effect, who used it. */

type Detail = PromotionRow & { stats: PromotionStats; economics: Economics };
const rate = (value: number | null | undefined) => (value == null ? '—' : `${(value * 100).toFixed(1)} %`);
const COLUMNS = [
  'created_at',
  'shop_name',
  'tenant_id',
  'creator_name',
  'deal_type',
  'deal_id',
  'state',
  'settled_amount_paisa',
  'reserved_paisa',
  'consumed_paisa',
  'credited_paisa',
  'decided_by',
  'decision_reason',
];

export default function PromotionPage() {
  const { id } = useParams<{ id: string }>();
  const admin = useAdmin();
  const { data, error, reload } = useAdminData<Detail>(`/promotions/${id}`);
  const uses = useAdminData<{ items: PromotionUse[] }>(`/promotions/${id}/redemptions`);
  const [editing, setEditing] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const [now] = useState(() => Date.now());
  if (!data) return error ? <Problem text={error} /> : <LogoLoader label="Loading…" />;
  const { stats } = data;
  const canWrite = admin.can('admin.promo_write');

  async function exportUses() {
    setFailed(null);
    try {
      const all = await admin.call<{ items: PromotionUse[] }>(`/promotions/${id}/redemptions?limit=500`);
      save(`promotion-${id.slice(0, 8)}.csv`, toCsv(all.items as unknown as Record<string, unknown>[], COLUMNS));
    } catch (caught) {
      setFailed(problem(caught));
    }
  }

  if (editing) {
    return (
      <PromotionForm
        row={data}
        onCancel={() => setEditing(false)}
        onSaved={() => {
          setEditing(false);
          reload();
        }}
      />
    );
  }
  return (
    <>
      <header className="admin__head">
        <div>
          <Link href={admin.href('/promotions')} className="card__hint">
            ← Promotions
          </Link>
          <h1>
            {data.name_en} <StatusChip status={data.status} />
          </h1>
          <p className="card__hint">
            {data.rule_en} · {when(data.valid_from)} to {when(data.valid_to)}
          </p>
        </div>
        {data.type === 'COUPON' ? (
          <Link className="btn btn--ghost" href={admin.href(`/coupons?promotion=${id}`)}>
            Codes
          </Link>
        ) : null}
        {canWrite && data.status !== 'ENDED' ? (
          <button type="button" className="btn btn--ghost" onClick={() => setEditing(true)}>
            Change
          </button>
        ) : null}
        {canWrite ? <Moves row={data} onChange={reload} /> : null}
      </header>
      <Problem text={error ?? failed} />
      <div className="admin__tiles" data-testid="promo-stats">
        {[
          ['Uses', String(stats.uses), `${stats.redeemers} shops${stats.held ? `, ${stats.held} held` : ''}`],
          ['Cost so far', taka(stats.cost_paisa), `${taka(stats.waived_paisa)} fees, ${taka(stats.credit_cost_paisa)} SMS and calls`],
          ['Promised', taka(stats.reserved_paisa), 'set aside for open deals'],
          ['Came back, 90 days', taka(stats.return_90d_paisa), 'net fees on their later deals'],
          ['Return', stats.roi_90d == null ? '—' : `${Math.round(stats.roi_90d * 100)} %`, 'above 0 = it earned'],
          ['Made another deal', rate(stats.activation_rate), 'of the shops that used it'],
        ].map(([label, value, hint]) => (
          <div key={label} className="stat">
            <span className="card__hint">{label}</span>
            <span className="stat__value">{value}</span>
            <span className="card__hint">{hint}</span>
          </div>
        ))}
      </div>
      <div className="admin__split">
        <section className="card card__body">
          <h2>Has it paid for itself?</h2>
          {stats.cost_paisa > 0 ? (
            <PaybackChart curve={stats.curve_paisa} cost={stats.cost_paisa} payback={stats.payback_day} />
          ) : (
            <p className="card__hint">It has cost nothing yet.</p>
          )}
          <h2 style={{ marginTop: 20 }}>Did it make the difference?</h2>
          {stats.lift ? <LiftText lift={stats.lift} /> : <BeforeAfter data={stats.before_after} />}
        </section>
        <aside className="admin__aside">
          <div className="card card__body">
            <h2>Budget</h2>
            <Budget row={data} />
          </div>
          <div className="card card__body">
            <h2>The plan</h2>
            <MathPanel economics={data.economics} runway={data.status === 'ACTIVE' ? runwayDays(data, now) : null} />
          </div>
        </aside>
      </div>
      <section className="card card__body">
        <div className="admin__head">
          <h2>Who used it</h2>
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => void exportUses()}>
            Export (CSV)
          </button>
        </div>
        <Problem text={uses.error} />
        {uses.data ? <Uses items={uses.data.items} /> : null}
      </section>
    </>
  );
}

function LiftText({ lift }: { lift: Lift }) {
  if (!lift.enough_data) {
    return (
      <p data-testid="promo-lift">
        Not enough data: it needs 100 shops in each group. Now {lift.treated_shops} with the offer and {lift.holdout_shops} without.
      </p>
    );
  }
  const points = (value = 0) => `${value > 0 ? '+' : ''}${(value * 100).toFixed(1)}`;
  const sure = (lift.low ?? 0) > 0 || (lift.high ?? 0) < 0;
  return (
    <p data-testid="promo-lift">
      <strong>{points(lift.lift)} points</strong> (between {points(lift.low)} and {points(lift.high)}, 95 % sure). With the offer {rate(lift.treated_rate)} of{' '}
      {lift.treated_shops} shops made another deal, without it {rate(lift.holdout_rate)} of {lift.holdout_shops}.{' '}
      {sure ? '' : 'The range includes 0, so it may be chance.'}
    </p>
  );
}

function BeforeAfter({ data }: { data: PromotionStats['before_after'] }) {
  if (!data) return <p className="card__hint">No comparison group was set, so this cannot be measured.</p>;
  return (
    <>
      <table className="table">
        <thead>
          <tr>
            <th>All shops</th>
            <th className="num">Deals</th>
            <th className="num">Value</th>
            <th className="num">Shops</th>
          </tr>
        </thead>
        <tbody>
          {(['before', 'after'] as const).map((side) => (
            <tr key={side}>
              <td>{side === 'before' ? '28 days before' : `first ${data.days_after} days with it`}</td>
              <td className="num">{data[side].deals}</td>
              <td className="num">{taka(data[side].deals_paisa)}</td>
              <td className="num">{data[side].shops}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="card__hint">An advertised offer is for everybody, so there is no group to compare with. Other things changed too: this does not prove the offer did it.</p>
    </>
  );
}
