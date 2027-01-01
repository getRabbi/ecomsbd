'use client';

import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';

import {
  axisNumber,
  barParts,
  barWidth,
  barX,
  labelled,
  lineX,
  linePath,
  nearest,
  running,
  scaleOf,
  slotOf,
  sumOf,
  yOf,
  type Box,
  type EarnPoint,
  type EarningsSeries,
} from '@/lib/earnings-chart';

import { useSums } from './parts';

export type ChartView = 'total' | 'bars' | 'table';

const PHONE = 520;

/** The width it has on the page, so its letters keep their size on every screen. */
function useWidth() {
  const ref = useRef<HTMLDivElement | null>(null);
  const [width, setWidth] = useState(700);
  useEffect(() => {
    const node = ref.current;
    if (!node) return undefined;
    const observer = new ResizeObserver(([entry]) => {
      if (entry && entry.contentRect.width > 0) setWidth(Math.round(entry.contentRect.width));
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

/** A point's date in words: a day, the first day of a week, or a month. */
export function usePointName(bucket: EarningsSeries['bucket']) {
  const { t, day, month, monthYear } = useSums();
  return (point: Pick<EarnPoint, 'date'>, short = false): string => {
    if (bucket === 'month') return short ? month(point.date) : monthYear(point.date);
    return bucket === 'week' && !short ? t('se.weekOf', { date: day(point.date) }) : day(point.date);
  };
}

/**
 * The earnings chart: the running total against the period before, or campaigns and
 * commission per day, week or month. Drawn by hand as SVG. The date under the pointer is
 * read out; with the keyboard the chart is one stop and the arrows walk its dates. On a
 * phone a sideways drag reads it and the last date stays, while the page still scrolls.
 */
export function EarningsChart({ series, view, label }: { series: EarningsSeries; view: Exclude<ChartView, 'table'>; label: string }) {
  const { t, locale, money, num } = useSums();
  const nameOf = usePointName(series.bucket);
  const [box, width] = useWidth();
  const [at, setAt] = useState<number | null>(null);

  const points = series.points;
  const n = points.length;
  const small = width < PHONE;
  const height = small ? 230 : 320;
  const area: Box = { left: small ? 40 : 52, right: width - (small ? 8 : 12), top: 14, bottom: height - 30 };
  const totals = running(points);
  const before = view === 'total' ? running(series.previous?.points ?? []).slice(0, n) : [];
  const top = scaleOf(view === 'total' ? Math.max(0, ...totals, ...before) : Math.max(0, ...points.map((p) => Math.max(0, p.campaign_paisa) + Math.max(0, p.commission_paisa))));
  const x = useCallback((i: number) => (view === 'total' ? lineX(i, n, area) : barX(i, n, area)), [view, n, area.left, area.right]); // eslint-disable-line react-hooks/exhaustive-deps
  const y = (paisa: number) => yOf(paisa, top.top, area);
  const shown = at === null ? null : Math.min(at, n - 1);
  const point = shown === null ? null : points[shown];

  function read(event: PointerEvent<HTMLDivElement>) {
    const left = event.currentTarget.getBoundingClientRect().left;
    setAt(nearest(event.clientX - left, n, area, view === 'total' ? 'line' : 'bars'));
  }

  function walk(event: KeyboardEvent<HTMLDivElement>) {
    const from = shown ?? n - 1;
    const next = { ArrowLeft: from - 1, ArrowDown: from - 1, ArrowRight: from + 1, ArrowUp: from + 1, Home: 0, End: n - 1 }[event.key];
    if (event.key === 'Escape') setAt(null);
    if (next === undefined) return;
    event.preventDefault();
    setAt(Math.min(n - 1, Math.max(0, next)));
  }

  const axis = (paisa: number) => {
    const { n: value, unit } = axisNumber(paisa);
    return unit ? t(`se.axis.${unit}`, { n: num(value) }) : num(value);
  };
  const words = (p: EarnPoint, i: number) =>
    [
      nameOf(p),
      view === 'total' ? `${money(totals[i] ?? 0)} ${t('se.soFar')}` : `${money(sumOf(p))} ${t('se.earnedWord')}`,
      `${money(p.campaign_paisa)} ${t('se.tipCampaigns')}`,
      `${money(p.commission_paisa)} ${t('se.tipCommission', { n: p.orders })}`,
    ] as const;
  const now = shown === null || !point ? null : words(point, shown);
  const mid = shown === null ? 0 : x(shown);
  const tip = small ? 170 : 200;

  return (
    <div
      ref={box}
      className="sf-chart"
      role="slider"
      tabIndex={0}
      aria-label={`${label}. ${t('se.chartHelp')}`}
      aria-valuemin={0}
      aria-valuemax={Math.max(0, n - 1)}
      aria-valuenow={shown ?? Math.max(0, n - 1)}
      aria-valuetext={words(points[shown ?? n - 1]!, shown ?? n - 1).join(', ')}
      onKeyDown={walk}
      onFocus={(event) => {
        if (event.currentTarget.matches(':focus-visible')) setAt((value) => value ?? n - 1);
      }}
      onBlur={() => setAt(null)}
      onPointerDown={read}
      onPointerMove={read}
      onPointerLeave={(event) => {
        // A finger that lifts leaves its date on the screen; a mouse takes it away.
        if (event.pointerType === 'mouse') setAt(null);
      }}
      data-testid="earnings-chart"
      data-view={view}
    >
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
        {top.ticks.map((tick) => (
          <g key={tick}>
            <line x1={area.left} x2={area.right} y1={y(tick)} y2={y(tick)} stroke={tick ? '#eef0f5' : '#cfd3df'} />
            <text x={area.left - 8} y={y(tick) + 4} textAnchor="end">
              {axis(tick)}
            </text>
          </g>
        ))}
        {labelled(n, small ? 4 : 6).map((i) => (
          <text key={i} x={x(i)} y={height - 8} textAnchor={n > 1 && i === n - 1 ? 'end' : n > 1 && i === 0 && view === 'total' ? 'start' : 'middle'}>
            {nameOf(points[i]!, true)}
          </text>
        ))}
        {view === 'total' ? (
          <>
            {n > 1 ? <path d={`${linePath(totals.map((paisa, i) => [x(i), y(paisa)]))}L${x(n - 1)} ${area.bottom}L${x(0)} ${area.bottom}Z`} fill="#6544ed" fillOpacity="0.1" /> : null}
            {before.length > 1 ? <path d={linePath(before.map((paisa, i) => [x(i), y(paisa)]))} fill="none" stroke="#8b90a0" strokeWidth="1.6" strokeDasharray="4 4" /> : null}
            <path d={linePath(totals.map((paisa, i) => [x(i), y(paisa)]))} fill="none" stroke="#6544ed" strokeWidth="2.4" strokeLinejoin="round" strokeLinecap="round" />
            <circle cx={x(n - 1)} cy={y(totals[n - 1] ?? 0)} r="4" fill="#6544ed" />
          </>
        ) : (
          points.map((p, i) => (
            <g key={p.date} opacity={shown === null || shown === i ? 1 : 0.45}>
              {barParts(p, top.top, area).map((part) => (
                <rect
                  key={part.kind}
                  x={x(i) - barWidth(n, area) / 2}
                  y={part.y}
                  width={barWidth(n, area)}
                  height={part.height}
                  rx={Math.min(3, slotOf(n, area) / 6)}
                  fill={part.kind === 'campaign' ? '#6544ed' : '#0d9488'}
                />
              ))}
            </g>
          ))
        )}
        {shown !== null ? (
          <>
            <line x1={mid} x2={mid} y1={area.top} y2={area.bottom} stroke="#171923" strokeOpacity="0.35" />
            {view === 'total' ? <circle cx={mid} cy={y(totals[shown] ?? 0)} r="5" fill="#fff" stroke="#6544ed" strokeWidth="2.4" /> : null}
          </>
        ) : null}
      </svg>
      {now ? (
        <div className="sf-tip" style={{ width: tip, left: Math.min(Math.max(0, mid - tip / 2), Math.max(0, width - tip)) }} aria-hidden="true" lang={locale}>
          <span>{now[0]}</span>
          <b>{now[1]}</b>
          <span>
            <i style={{ background: '#a994ff' }} />
            {now[2]}
          </span>
          <span>
            <i style={{ background: '#2dd4bf' }} />
            {now[3]}
          </span>
        </div>
      ) : null}
    </div>
  );
}

/** The same numbers as a list to read, newest first; for a phone, four short columns. */
export function EarningsTable({ series, label }: { series: EarningsSeries; label: string }) {
  const { t, money, num } = useSums();
  const nameOf = usePointName(series.bucket);
  const rows = [...series.points].reverse();
  return (
    <div className="sf-scroll" tabIndex={0} role="region" aria-label={label}>
      <table className="sf-table sf-table--sums" data-testid="earnings-table">
        <thead>
          <tr>
            <th scope="col">{t('se.col.date')}</th>
            <th scope="col">{t('se.campaigns')}</th>
            <th scope="col">{t('se.commission')}</th>
            <th scope="col">{t('se.orders')}</th>
            <th scope="col">{t('se.total')}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((point) => (
            <tr key={point.date}>
              <th scope="row">{nameOf(point)}</th>
              <td>{money(point.campaign_paisa)}</td>
              <td>{money(point.commission_paisa)}</td>
              <td>{num(point.orders)}</td>
              <td>
                <b>{money(sumOf(point))}</b>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
