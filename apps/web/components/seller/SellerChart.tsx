'use client';

import '@/lib/seller-register';
import '@/components/studio/studio.css';
import './seller.css';
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';

import { useSums } from '@/components/studio/parts';
import { axisNumber, barWidth, barX, labelled, lineX, linePath, nearest, yOf, type Box } from '@/lib/earnings-chart';
import { scaleFor, type ChartPoint, type ChartUnit } from '@/lib/seller-chart';

const PHONE = 520;
/** One metric at a time in the brand's colour, the period before as a dashed grey line. */
const MAIN = '#cf3800';
const SOFT = '#e7b9a5';
const BEFORE = '#8b90a0';

/** A bar with a round top that stands on the zero line. */
function barPath(x: number, y: number, width: number, bottom: number): string {
  const r = Math.min(4, width / 2, bottom - y);
  return `M${x} ${bottom}V${y + r}q0 ${-r} ${r} ${-r}h${width - 2 * r}q${r} 0 ${r} ${r}V${bottom}Z`;
}

/**
 * The seller's chart, drawn by hand as SVG: a line or bars, the value under the pointer read
 * out. With the keyboard it is one stop and the arrows walk its dates. On a phone a sideways
 * drag reads it and the last date stays, while the page still scrolls (M6).
 */
export function SellerChart({
  points,
  view,
  unit = 'money',
  label,
  beforeLabel,
  height,
  testId,
}: {
  points: ChartPoint[];
  view: 'line' | 'bars';
  unit?: ChartUnit;
  label: string;
  /** What the grey line is; needed when the points have a `before`. */
  beforeLabel?: string;
  height?: number;
  testId?: string;
}) {
  const { t, locale, money, num, count } = useSums();
  const box = useRef<HTMLDivElement | null>(null);
  // The width it has on the page, so its letters keep their size on every screen.
  const [width, setWidth] = useState(0);
  const [at, setAt] = useState<number | null>(null);
  useEffect(() => {
    const node = box.current;
    if (!node) return undefined;
    const observer = new ResizeObserver(([entry]) => {
      if (entry && entry.contentRect.width > 0) setWidth(Math.round(entry.contentRect.width));
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  const n = points.length;
  const small = width < PHONE;
  const tall = height ?? (small ? 200 : 220);
  const area: Box = { left: small ? 42 : 50, right: width - (small ? 8 : 12), top: 14, bottom: tall - 28 };
  const before = points.flatMap((point) => (point.before === undefined ? [] : [point.before]));
  const scale = scaleFor(Math.max(0, ...points.map((point) => point.value), ...before), unit);
  const x = (i: number) => (view === 'line' ? lineX(i, n, area) : barX(i, n, area));
  const y = (value: number) => yOf(value, scale.top, area);
  const shown = at === null ? null : Math.min(at, n - 1);
  const say = (value: number) => (unit === 'money' ? money(value) : count(value));
  const axis = (value: number) => {
    if (unit === 'count') return count(value);
    const { n: short, unit: size } = axisNumber(value);
    return size ? t(`se.axis.${size}`, { n: num(short) }) : num(short);
  };
  if (!n) return null;
  const words = (i: number) => {
    const point = points[i]!;
    return [point.name, say(point.value), point.before === undefined || !beforeLabel ? null : `${beforeLabel}: ${say(point.before)}`].filter(Boolean) as string[];
  };

  function read(event: PointerEvent<HTMLDivElement>) {
    const left = event.currentTarget.getBoundingClientRect().left;
    setAt(nearest(event.clientX - left, n, area, view));
  }

  function walk(event: KeyboardEvent<HTMLDivElement>) {
    const from = shown ?? n - 1;
    const next = { ArrowLeft: from - 1, ArrowDown: from - 1, ArrowRight: from + 1, ArrowUp: from + 1, Home: 0, End: n - 1 }[event.key];
    if (event.key === 'Escape') setAt(null);
    if (next === undefined) return;
    event.preventDefault();
    setAt(Math.min(n - 1, Math.max(0, next)));
  }

  const wide = view === 'bars' ? Math.min(28, barWidth(n, area) * 1.15) : 0;
  const tip = small ? 160 : 180;
  const mid = shown === null ? 0 : x(shown);
  const line = (values: number[]) => linePath(values.map((value, i) => [x(i), y(value)]));
  const values = points.map((point) => point.value);

  return (
    <div
      ref={box}
      className="sf-chart sl-chart"
      style={{ minHeight: tall }}
      role="slider"
      tabIndex={0}
      aria-label={`${label}. ${t('se.chartHelp')}`}
      aria-valuemin={0}
      aria-valuemax={Math.max(0, n - 1)}
      aria-valuenow={shown ?? n - 1}
      aria-valuetext={words(shown ?? n - 1).join(', ')}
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
      data-testid={testId ?? 'seller-chart'}
      data-view={view}
    >
      {width ? (
        <svg width={width} height={tall} viewBox={`0 0 ${width} ${tall}`} aria-hidden="true">
          {scale.ticks.map((tick) => (
            <g key={tick}>
              <line x1={area.left} x2={area.right} y1={y(tick)} y2={y(tick)} stroke={tick ? '#eceef4' : '#c5c9d5'} />
              <text x={area.left - 8} y={y(tick) + 4} textAnchor="end">
                {axis(tick)}
              </text>
            </g>
          ))}
          {labelled(n, small ? 4 : 6).map((i) => (
            <text key={i} x={x(i)} y={tall - 8} textAnchor={n > 1 && i === n - 1 ? 'end' : n > 1 && i === 0 && view === 'line' ? 'start' : 'middle'}>
              {points[i]!.short}
            </text>
          ))}
          {view === 'bars' ? (
            points.map((point, i) =>
              point.value > 0 ? (
                <path key={point.key} d={barPath(x(i) - wide / 2, Math.min(y(point.value), area.bottom - 2), wide, area.bottom)} fill={point.soft ? SOFT : MAIN} opacity={shown === null || shown === i ? 1 : 0.45} />
              ) : null,
            )
          ) : (
            <>
              {n > 1 ? <path d={`${line(values)}L${x(n - 1)} ${area.bottom}L${x(0)} ${area.bottom}Z`} fill={MAIN} fillOpacity="0.08" /> : null}
              {before.length > 1 ? <path d={line(before)} fill="none" stroke={BEFORE} strokeWidth="1.8" strokeDasharray="5 4" /> : null}
              {n > 1 ? <path d={line(values)} fill="none" stroke={MAIN} strokeWidth="2.4" strokeLinejoin="round" strokeLinecap="round" /> : null}
              <circle cx={x(n - 1)} cy={y(values[n - 1]!)} r="4.5" fill={MAIN} />
            </>
          )}
          {shown !== null && view === 'line' ? (
            <>
              <line x1={mid} x2={mid} y1={area.top} y2={area.bottom} stroke="#171923" strokeOpacity="0.35" />
              <circle cx={mid} cy={y(values[shown]!)} r="5" fill="#fff" stroke={MAIN} strokeWidth="2.4" />
            </>
          ) : null}
        </svg>
      ) : null}
      {shown !== null ? (
        <div className="sf-tip" style={{ width: tip, left: Math.min(Math.max(0, mid - tip / 2), Math.max(0, width - tip)) }} aria-hidden="true" lang={locale}>
          {words(shown).map((text, i) => (i === 1 ? <b key={i}>{text}</b> : <span key={i}>{text}</span>))}
        </div>
      ) : null}
    </div>
  );
}
