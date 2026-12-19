'use client';

import { useState, type PointerEvent } from 'react';

import { Problem, problem, useAdmin } from '@/components/admin/AdminConsole';
import { taka, type PromotionRow, type PromotionStatus, type PromotionUse, when } from '@/lib/admin-promos';

const STATUS: Record<PromotionStatus, [string, string]> = {
  DRAFT: ['chip chip--neutral', 'draft'],
  ACTIVE: ['chip chip--good', 'running'],
  PAUSED: ['chip chip--warn', 'paused'],
  ENDED: ['chip chip--neutral', 'ended'],
  EXHAUSTED: ['chip chip--bad', 'used up'],
};

export function StatusChip({ status }: { status: PromotionStatus }) {
  const [look, words] = STATUS[status];
  return <span className={look}>{words}</span>;
}

export function Budget({ row }: { row: PromotionRow }) {
  return (
    <div className="admin__budget">
      <span>
        {taka(row.used_paisa)} of {taka(row.budget_paisa)}
      </span>
      <span className="meter" aria-hidden="true">
        <span className="meter__fill" style={{ width: `${Math.min(100, (100 * row.used_paisa) / row.budget_paisa)}%` }} />
      </span>
    </div>
  );
}

/** Start, pause, resume, end. Ending cannot be undone, so it asks once more. */
export function Moves({ row, onChange }: { row: PromotionRow; onChange: () => void }) {
  const { call } = useAdmin();
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  async function move(step: string) {
    setBusy(true);
    setFailed(null);
    try {
      await call(`/promotions/${row.id}/${step}`, { method: 'POST' });
      setSure(false);
      onChange();
    } catch (caught) {
      setFailed(problem(caught));
    } finally {
      setBusy(false);
    }
  }
  const steps: Record<PromotionStatus, [string, string][]> = {
    DRAFT: [['activate', 'Start']],
    ACTIVE: [['pause', 'Pause']],
    PAUSED: [['resume', 'Resume']],
    EXHAUSTED: [['resume', 'Resume']],
    ENDED: [],
  };
  return (
    <>
      {steps[row.status].map(([step, words]) => (
        <button key={step} type="button" className="btn btn--primary btn--sm" disabled={busy} onClick={() => void move(step)} data-testid={`promo-${step}`}>
          {words}
        </button>
      ))}
      {row.status === 'DRAFT' || row.status === 'ENDED' ? null : (
        <button type="button" className={`btn btn--sm ${sure ? 'btn--danger' : 'btn--ghost'}`} disabled={busy} onClick={() => (sure ? void move('end') : setSure(true))}>
          {sure ? 'End for good?' : 'End'}
        </button>
      )}
      <Problem text={failed} />
    </>
  );
}

const USE: Record<string, string> = {
  RESERVED: 'set aside',
  CONSUMED: 'used',
  RELEASED: 'given back',
  HELD: 'held',
};

export function Uses({ items }: { items: PromotionUse[] }) {
  if (items.length === 0) return <p className="card__hint">Nobody has used it yet.</p>;
  return (
    <div className="tablewrap">
      <table className="table" data-testid="promo-uses">
        <thead>
          <tr>
            <th>When</th>
            <th>Shop</th>
            <th>Creator</th>
            <th>Deal</th>
            <th>State</th>
            <th className="num">Deal value</th>
            <th className="num">Saved</th>
          </tr>
        </thead>
        <tbody>
          {items.map((row) => (
            <tr key={row.id}>
              <td>{when(row.created_at)}</td>
              <td>{row.shop_name ?? row.tenant_id}</td>
              <td>{row.creator_name ?? '—'}</td>
              <td>{row.deal_type.toLowerCase()}</td>
              <td>
                {USE[row.state] ?? row.state.toLowerCase()}
                {row.decision_reason ? <div className="table__sub">{row.decision_reason}</div> : null}
              </td>
              <td className="num">{taka(row.settled_amount_paisa)}</td>
              <td className="num">{taka(row.consumed_paisa)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const W = 760;
const H = 240;
const PAD = { left: 64, right: 16, top: 16, bottom: 28 };

/**
 * What the shops brought back, added up by day since each one's first use, against what the
 * promotion cost. Where the line crosses the dashed one it has paid for itself.
 */
export function PaybackChart({ curve, cost, payback }: { curve: number[]; cost: number; payback: number | null }) {
  const [day, setDay] = useState<number | null>(null);
  const low = Math.min(0, ...curve);
  const high = Math.max(cost, ...curve, 1) * 1.12;
  const last = curve.length - 1;
  const x = (d: number) => PAD.left + (d / last) * (W - PAD.left - PAD.right);
  const y = (paisa: number) => H - PAD.bottom - ((paisa - low) / (high - low)) * (H - PAD.top - PAD.bottom);
  const whole = (paisa: number) => taka(Math.round(paisa / 100) * 100);

  function point(event: PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const at = ((event.clientX - box.left) / box.width) * W;
    setDay(Math.max(0, Math.min(last, Math.round(((at - PAD.left) / (W - PAD.left - PAD.right)) * last))));
  }
  const words = payback == null ? `Not paid back yet: ${whole(curve[last] ?? 0)} of ${whole(cost)}.` : `Paid back on day ${payback}.`;
  return (
    <figure style={{ margin: 0 }} data-testid="promo-payback">
      <div className="admin__chart">
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Net fees by day since the first use, against the cost. ${words}`} onPointerMove={point} onPointerLeave={() => setDay(null)}>
          {[0, high / 1.12 / 2, high / 1.12].map((tick) => (
            <g key={tick}>
              <line x1={PAD.left} x2={W - PAD.right} y1={y(tick)} y2={y(tick)} stroke="var(--stroke)" />
              <text x={PAD.left - 8} y={y(tick) + 4} textAnchor="end" fontSize="11" fill="var(--muted)">
                {whole(tick)}
              </text>
            </g>
          ))}
          {[0, 30, 60, last].map((d) => (
            <text key={d} x={x(d)} y={H - 8} textAnchor={d === last ? 'end' : 'middle'} fontSize="11" fill="var(--muted)">
              {d === 0 ? 'first use' : `day ${d}`}
            </text>
          ))}
          <line x1={PAD.left} x2={W - PAD.right} y1={y(cost)} y2={y(cost)} stroke="var(--muted)" strokeWidth="1.5" strokeDasharray="5 4" />
          <text x={W - PAD.right} y={y(cost) - 6} textAnchor="end" fontSize="12" fill="var(--ink)">
            Cost {whole(cost)}
          </text>
          <polyline points={curve.map((paisa, d) => `${x(d).toFixed(1)},${y(paisa).toFixed(1)}`).join(' ')} fill="none" stroke="var(--brand)" strokeWidth="2" strokeLinejoin="round" />
          {payback == null ? null : (
            <g>
              <circle cx={x(payback)} cy={y(curve[payback] ?? 0)} r="5" fill="var(--brand)" stroke="var(--surface)" strokeWidth="2" />
              <text x={x(payback) + 10} y={y(curve[payback] ?? 0) + 18} fontSize="12" fill="var(--ink)">
                Paid back, day {payback}
              </text>
            </g>
          )}
          {day == null ? null : (
            <g>
              <line x1={x(day)} x2={x(day)} y1={PAD.top} y2={H - PAD.bottom} stroke="var(--muted)" />
              <circle cx={x(day)} cy={y(curve[day] ?? 0)} r="4" fill="var(--brand)" stroke="var(--surface)" strokeWidth="2" />
            </g>
          )}
        </svg>
        {day == null ? null : (
          <div className="admin__tip" style={{ left: `clamp(80px, ${(100 * x(day)) / W}%, calc(100% - 80px))` }}>
            Day {day}: {taka(curve[day])}
          </div>
        )}
      </div>
      <figcaption className="card__hint">{words} Net fees after VAT and collection, from the shops that used it.</figcaption>
      <details>
        <summary className="card__hint">As a table</summary>
        <table className="table">
          <thead>
            <tr>
              <th>Day</th>
              <th className="num">Net fees so far</th>
            </tr>
          </thead>
          <tbody>
            {curve
              .map((paisa, d) => [d, paisa] as const)
              .filter(([d]) => d % 10 === 0 || d === last)
              .map(([d, paisa]) => (
                <tr key={d}>
                  <td>{d}</td>
                  <td className="num">{taka(paisa)}</td>
                </tr>
              ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
