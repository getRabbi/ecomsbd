'use client';

/**
 * A16 / A-3: small SVG charts, each a <figure> with a title and a text summary (the
 * tables hold the data). No chart library: a few hundred bytes each, drawn in the browser.
 */

import type { ReactNode } from 'react';

export interface Bar {
  label: string;
  /** Stacked parts, bottom first. */
  parts: { value: number; color: string; name: string }[];
}

export function ChartFigure({ title, summary, children }: { title: string; summary: string; children: ReactNode }) {
  return (
    <figure className="anchart" style={{ margin: 0 }}>
      <div role="img" aria-label={`${title}. ${summary}`}>
        {children}
      </div>
      <figcaption className="card__hint">{summary}</figcaption>
    </figure>
  );
}

export function Sparkline({ values, color = 'var(--brand)' }: { values: number[]; color?: string }) {
  if (values.length < 2) return null;
  const w = 96;
  const h = 26;
  const max = Math.max(...values, 1);
  const step = w / (values.length - 1);
  const points = values.map((v, i) => `${(i * step).toFixed(1)},${(h - 2 - (v / max) * (h - 4)).toFixed(1)}`).join(' ');
  return (
    <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} aria-hidden="true">
      <polyline points={points} fill="none" stroke={color} strokeWidth="1.6" strokeLinejoin="round" />
    </svg>
  );
}

export function StackedBars({ bars, format }: { bars: Bar[]; format: (n: number) => string }) {
  const h = 160;
  const max = Math.max(1, ...bars.map((b) => b.parts.reduce((s, p) => s + p.value, 0)));
  const gap = 6;
  const bw = Math.max(8, Math.min(42, (560 - gap * bars.length) / Math.max(bars.length, 1)));
  const width = bars.length * (bw + gap) + gap;
  return (
    <svg viewBox={`0 0 ${width} ${h + 22}`} width="100%" height={h + 22} preserveAspectRatio="xMinYMid meet" aria-hidden="true">
      <line x1="0" x2={width} y1={h} y2={h} stroke="var(--stroke)" />
      {bars.map((bar, i) => {
        let y = h;
        const x = gap + i * (bw + gap);
        const total = bar.parts.reduce((s, p) => s + p.value, 0);
        return (
          <g key={`${bar.label}-${i}`}>
            {bar.parts.map((part) => {
              const ph = (part.value / max) * (h - 18);
              y -= ph;
              return part.value > 0 ? <rect key={part.name} x={x} y={y} width={bw} height={ph} rx="2" fill={part.color} /> : null;
            })}
            {total > 0 ? (
              <text x={x + bw / 2} y={y - 4} fontSize="9" textAnchor="middle" fill="var(--muted)">
                {format(total)}
              </text>
            ) : null}
            <text x={x + bw / 2} y={h + 14} fontSize="9" textAnchor="middle" fill="var(--muted)">
              {bar.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

export interface Dot {
  id: string;
  name: string;
  orders: number;
  rateBps: number | null;
  commission: number;
  early: boolean;
}

/** A9: orders across, delivery rate up (60–100 %), circle = commission; lines at the median and 85 %. */
export function Quadrant({
  dots,
  median,
  labels,
  onPick,
}: {
  dots: Dot[];
  median: number | null;
  labels: { tl: string; tr: string; bl: string; br: string; x: string; y: string };
  onPick: (id: string) => void;
}) {
  const W = 560;
  const H = 260;
  const pad = 28;
  const maxOrders = Math.max(10, ...dots.map((d) => d.orders)) * 1.08;
  const maxC = Math.max(1, ...dots.map((d) => d.commission));
  const x = (o: number) => pad + (o / maxOrders) * (W - 2 * pad);
  const y = (bps: number) => H - pad - ((Math.max(6000, Math.min(10_000, bps)) - 6000) / 4000) * (H - 2 * pad);
  const mx = median != null ? x(median) : W / 2;
  const my = y(8500);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height={H} aria-hidden="true">
      <rect x={pad} y={pad} width={W - 2 * pad} height={H - 2 * pad} fill="none" stroke="var(--stroke)" />
      <line x1={mx} x2={mx} y1={pad} y2={H - pad} stroke="var(--stroke-strong)" strokeDasharray="4 4" />
      <line x1={pad} x2={W - pad} y1={my} y2={my} stroke="var(--stroke-strong)" strokeDasharray="4 4" />
      <text x={pad + 6} y={pad + 14} fontSize="10" fill="var(--muted)">{labels.tl}</text>
      <text x={W - pad - 6} y={pad + 14} fontSize="10" fill="var(--muted)" textAnchor="end">{labels.tr}</text>
      <text x={pad + 6} y={H - pad - 6} fontSize="10" fill="var(--muted)">{labels.bl}</text>
      <text x={W - pad - 6} y={H - pad - 6} fontSize="10" fill="var(--muted)" textAnchor="end">{labels.br}</text>
      <text x={W - pad} y={H - 8} fontSize="10" fill="var(--muted)" textAnchor="end">{labels.x}</text>
      <text x={8} y={pad - 10} fontSize="10" fill="var(--muted)">{labels.y}</text>
      {dots.map((d) => {
        const r = 5 + 12 * Math.sqrt(d.commission / maxC);
        return (
          <g key={d.id} onClick={() => onPick(d.id)} style={{ cursor: 'pointer' }}>
            <title>{d.name}</title>
            <circle
              cx={x(d.orders)}
              cy={y(d.rateBps ?? 6000)}
              r={r}
              fill={d.early ? 'none' : 'var(--brand)'}
              fillOpacity={d.early ? 0 : 0.55}
              stroke="var(--brand)"
              strokeWidth="1.5"
            />
          </g>
        );
      })}
    </svg>
  );
}

/** A11: 7 days (Saturday first) × 5 slots. */
export function Heatmap({ cells, days, slots }: { cells: number[][]; days: string[]; slots: string[] }) {
  const max = Math.max(1, ...cells.flat());
  const cw = 44;
  const ch = 26;
  const left = 110;
  return (
    <svg viewBox={`0 0 ${left + days.length * cw} ${18 + slots.length * ch}`} width="100%" height={18 + slots.length * ch} aria-hidden="true">
      {days.map((d, i) => (
        <text key={d} x={left + i * cw + cw / 2} y="12" fontSize="10" textAnchor="middle" fill="var(--muted)">
          {d}
        </text>
      ))}
      {slots.map((s, r) => (
        <g key={s}>
          <text x="0" y={18 + r * ch + ch / 2 + 3} fontSize="10" fill="var(--muted)">
            {s}
          </text>
          {(cells[r] ?? []).map((n, c) => (
            <g key={c}>
              <rect
                x={left + c * cw + 2}
                y={18 + r * ch + 2}
                width={cw - 4}
                height={ch - 4}
                rx="4"
                fill="var(--brand)"
                fillOpacity={n ? 0.12 + 0.78 * (n / max) : 0.04}
              />
              {n ? (
                <text x={left + c * cw + cw / 2} y={18 + r * ch + ch / 2 + 3} fontSize="10" textAnchor="middle" fill="var(--ink)">
                  {n}
                </text>
              ) : null}
            </g>
          ))}
        </g>
      ))}
    </svg>
  );
}

/** The creator panel: orders per day for 30 days, ▲ on post days. */
export function DailyBars({ days }: { days: { day: string; orders: number; posted: boolean }[] }) {
  const h = 90;
  const bw = 12;
  const gap = 3;
  const max = Math.max(1, ...days.map((d) => d.orders));
  const width = days.length * (bw + gap);
  return (
    <svg viewBox={`0 0 ${width} ${h + 14}`} width="100%" height={h + 14} preserveAspectRatio="xMinYMid meet" aria-hidden="true">
      {days.map((d, i) => {
        const bh = (d.orders / max) * (h - 16);
        const x = i * (bw + gap);
        return (
          <g key={d.day}>
            {d.orders ? <rect x={x} y={h - bh} width={bw} height={bh} rx="2" fill="var(--brand)" /> : null}
            {d.posted ? (
              <text x={x + bw / 2} y={h + 12} fontSize="10" textAnchor="middle" fill="var(--warn)">
                ▲
              </text>
            ) : null}
          </g>
        );
      })}
    </svg>
  );
}
