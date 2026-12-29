'use client';

import { useState, type KeyboardEvent, type PointerEvent } from 'react';

import { given, plot, whenLine, type ViewPoint } from '@/lib/tiktok';
import { useSession } from '@/lib/session';

import styles from './tiktok.module.css';

/** The drawing's own units; it stretches to the box, so words and the dot are not in it. */
const W = 560;
const H = 150;
const PAD = { left: 8, right: 8, top: 12, bottom: 8 };

/**
 * Views over time: one line, so no legend. The highest and lowest readings are written on
 * the chart, the line above it reads the point under the pointer (or the arrow keys), and
 * the same readings are a table below.
 */
export function ViewsChart({ series }: { series: readonly ViewPoint[] }) {
  const { t, locale } = useSession();
  const [at, setAt] = useState<number | null>(null);
  const { points, low, high } = plot(series, W - PAD.left - PAD.right, H - PAD.top - PAD.bottom);
  const last = points.length - 1;
  if (last < 1) return null;
  const shown = points[Math.min(at ?? last, last)];
  if (!shown) return null;

  function move(event: PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const x = ((event.clientX - box.left) / box.width) * W - PAD.left;
    let nearest = 0;
    points.forEach((p, i) => {
      if (Math.abs(p.x - x) < Math.abs((points[nearest]?.x ?? 0) - x)) nearest = i;
    });
    setAt(nearest);
  }

  function key(event: KeyboardEvent) {
    const step = event.key === 'ArrowLeft' ? -1 : event.key === 'ArrowRight' ? 1 : 0;
    if (!step) return;
    event.preventDefault();
    setAt(Math.max(0, Math.min(last, (at ?? last) + step)));
  }

  const line = points.map((p) => `${(p.x + PAD.left).toFixed(1)},${(p.y + PAD.top).toFixed(1)}`).join(' ');
  return (
    <figure className={styles.chart}>
      <figcaption className={styles.readout}>
        <span>{t('tt.perf.chart')}</span>
        <span aria-live="polite">
          <strong>{given(shown.point.views, locale)}</strong> · {whenLine(shown.point.read_at, locale)}
        </span>
      </figcaption>
      <div className={styles.plot}>
        <svg
          viewBox={`0 0 ${W} ${H}`}
          preserveAspectRatio="none"
          role="img"
          tabIndex={0}
          aria-label={`${t('tt.perf.chart')}: ${given(low, locale)} → ${given(high, locale)}`}
          onPointerMove={move}
          onPointerLeave={() => setAt(null)}
          onKeyDown={key}
        >
          <line x1={0} x2={W} y1={H - PAD.bottom} y2={H - PAD.bottom} stroke="var(--stroke)" />
          <line x1={0} x2={W} y1={PAD.top} y2={PAD.top} stroke="var(--stroke)" />
          <polyline
            points={line} fill="none" stroke="var(--brand)" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round"
            vectorEffect="non-scaling-stroke"
          />
          {at !== null ? (
            <line x1={shown.x + PAD.left} x2={shown.x + PAD.left} y1={PAD.top} y2={H - PAD.bottom} stroke="var(--stroke-strong)" vectorEffect="non-scaling-stroke" />
          ) : null}
        </svg>
        <span className={styles.high} aria-hidden="true">{given(high, locale)}</span>
        {low !== high ? <span className={styles.low} aria-hidden="true">{given(low, locale)}</span> : null}
        <span
          className={styles.dot} aria-hidden="true"
          style={{ left: `${((shown.x + PAD.left) / W) * 100}%`, top: `${((shown.y + PAD.top) / H) * 100}%` }}
        />
      </div>
      <details>
        <summary>{t('tt.perf.table')}</summary>
        <div className="tablewrap" tabIndex={0}>
          <table className="table">
            <thead>
              <tr>
                {(['time', 'views', 'likes', 'comments', 'shares'] as const).map((k) => <th key={k}>{t(`tt.perf.${k}`)}</th>)}
              </tr>
            </thead>
            <tbody>
              {[...series].reverse().map((p) => (
                <tr key={p.read_at}>
                  <td>{whenLine(p.read_at, locale)}</td>
                  {[p.views, p.likes, p.comments, p.shares].map((n, i) => <td key={i}>{given(n, locale)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
