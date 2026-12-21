'use client';

import { Problem, useAdminData } from '@/components/admin/AdminConsole';
import { LogoLoader } from '@/components/Loader';
import { taka } from '@/lib/admin-promos';

/** The Growth trial (PLAN_TRIAL): started, running, converted to a paid plan, flagged for review. */
export function TrialStats() {
  const { data, error } = useAdminData<{ started: number; running: number; converted: number; conversion_pct: number | null; flagged: number; review_paisa: number }>('/plans/trial');
  if (!data) return error ? <Problem text={error} /> : <LogoLoader label="Loading…" />;
  const tiles: [string, string, string][] = [
    ['Trials started', String(data.started), `${data.running} still running`],
    ['Paid after the trial', String(data.converted), data.conversion_pct === null ? 'no trial has ended yet' : `${data.conversion_pct} % of ended trials`],
    ['Deals flagged', String(data.flagged), `over ${taka(data.review_paisa)} on a trial, for review`],
  ];
  return (
    <section className="card card__body" data-testid="trial-stats">
      <h2>Growth trial</h2>
      <div className="admin__tiles">
        {tiles.map(([label, value, hint]) => (
          <div className="stat" key={label}>
            <span className="card__hint">{label}</span>
            <span className="stat__value">{value}</span>
            <span className="card__hint">{hint}</span>
          </div>
        ))}
      </div>
    </section>
  );
}
