'use client';

import { formatPaisa } from '@/lib/money';

/**
 * Six months of delivered earnings (V5 §5.3.7). One series, so no legend: the
 * card title names it. Thin bars with a 4px rounded data-end on the baseline,
 * a recessive baseline, the current month labelled, a hover title on each bar,
 * and the same numbers as a table for screen readers.
 */
export function MonthlyBars({
  months,
  locale,
  caption,
}: {
  months: { month: string; earned_paisa: number }[];
  locale: string;
  caption: string;
}) {
  const width = 360;
  const height = 150;
  const base = height - 22;
  const slot = width / Math.max(1, months.length);
  const bar = Math.min(28, slot * 0.5);
  const max = Math.max(1, ...months.map((m) => m.earned_paisa));
  const label = (month: string) =>
    new Date(`${month}-01T00:00:00`).toLocaleDateString(locale === 'bn' ? 'bn-BD' : 'en-GB', { month: 'short' });

  return (
    <figure style={{ margin: 0 }}>
      <svg viewBox={`0 0 ${width} ${height}`} width="100%" role="img" aria-label={caption}>
        <line x1={0} x2={width} y1={base} y2={base} stroke="var(--stroke)" strokeWidth={1} />
        {months.map((m, index) => {
          const h = Math.round(((base - 18) * m.earned_paisa) / max);
          const x = index * slot + (slot - bar) / 2;
          const y = base - h;
          const r = Math.min(4, h / 2, bar / 2);
          const last = index === months.length - 1;
          const amount = formatPaisa(m.earned_paisa, { locale });
          return (
            <g key={m.month}>
              {h > 0 ? (
                <path
                  d={`M${x},${base} V${y + r} Q${x},${y} ${x + r},${y} H${x + bar - r} Q${x + bar},${y} ${x + bar},${y + r} V${base} Z`}
                  fill="var(--brand)"
                >
                  <title>{`${label(m.month)}: ${amount}`}</title>
                </path>
              ) : null}
              {/* A wider invisible target so the hover title is easy to reach. */}
              <rect x={index * slot} y={0} width={slot} height={base} fill="transparent">
                <title>{`${label(m.month)}: ${amount}`}</title>
              </rect>
              <text x={x + bar / 2} y={height - 6} textAnchor="middle" fontSize={11} fill="var(--muted)">
                {label(m.month)}
              </text>
              {last && m.earned_paisa > 0 ? (
                <text x={x + bar / 2} y={y - 6} textAnchor="middle" fontSize={11} fill="var(--ink)">
                  {amount}
                </text>
              ) : null}
            </g>
          );
        })}
      </svg>
      <table className="sr-only">
        <caption>{caption}</caption>
        <tbody>
          {months.map((m) => (
            <tr key={m.month}>
              <th scope="row">{label(m.month)}</th>
              <td>{formatPaisa(m.earned_paisa, { locale })}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}
