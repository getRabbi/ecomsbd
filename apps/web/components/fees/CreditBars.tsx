'use client';

import { TopUpLink } from '@/components/fees/TopUp';
import { count, fillFee } from '@/lib/fees';
import { creditBars, creditLevel, plansCopy, type CreditBalance, type Credits } from '@/lib/plans';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

const TONE = { plan: 'var(--brand)', ad_bonus: 'var(--good)', grants: 'var(--warn)', bought: 'var(--ink-2, var(--brand))' } as const;

/** What is left of SMS and calls, by source, and about how many days at this speed. */
export function CreditBars({ kinds = ['SMS', 'CALLS'], compact = false }: { kinds?: CreditBalance['kind'][]; compact?: boolean }) {
  const answer = useApi<Credits>('/billing/credits');
  if (!answer.data) return null;
  const rows = answer.data.credits.filter((row) => kinds.includes(row.kind));
  return (
    <div className={compact ? undefined : 'statgrid'} data-testid="credit-bars">
      {rows.map((row) => (
        <CreditRow key={row.kind} row={row} lowPct={answer.data!.low_balance_pct} compact={compact} />
      ))}
    </div>
  );
}

function CreditRow({ row, lowPct, compact }: { row: CreditBalance; lowPct: number; compact: boolean }) {
  const { locale } = useSession();
  const c = plansCopy[locale];
  const n = (value: number) => count(value, locale);
  const level = creditLevel(row, lowPct);
  const name = row.kind === 'SMS' ? (locale === 'bn' ? 'এসএমএস' : 'SMS') : locale === 'bn' ? 'কল' : 'Calls';
  return (
    <div className="stat" style={{ alignContent: 'start' }} data-testid={`credit-${row.kind}`}>
      <span className="card__hint">
        {name}
        {level === 'low' ? <strong style={{ color: 'var(--warn)' }}> · {c.low}</strong> : null}
        {level === 'empty' ? <strong style={{ color: 'var(--bad)' }}> · {c.empty}</strong> : null}
      </span>
      {level === 'free' ? (
        <span>{c.unlimited}</span>
      ) : (
        <>
          <span className="stat__value">{fillFee(c.left, { n: n(row.total_left ?? 0) })}</span>
          <span className="meter" aria-hidden="true" style={{ display: 'flex', overflow: 'hidden' }}>
            {creditBars(row).map((bar) => (
              <span key={bar.source} className="meter__fill" style={{ width: `${bar.pct}%`, background: TONE[bar.source], borderRadius: 0 }} />
            ))}
          </span>
          {compact ? null : (
            <span className="card__hint">
              {creditBars(row)
                .map((bar) => `${c.source[bar.source]} ${n(bar.units)}`)
                .join(' · ')}
            </span>
          )}
          {row.days_left !== null ? <span className="card__hint">{fillFee(c.daysLeft, { n: n(row.days_left) })}</span> : null}
        </>
      )}
      {level === 'low' || level === 'empty' || !compact ? <TopUpLink ghost={level === 'ok'} /> : null}
    </div>
  );
}
