'use client';

import '@/lib/studio-final-register';
import './studio.css';
import { usePathname, useSearchParams } from 'next/navigation';
import { useCallback, useRef, type ReactNode } from 'react';

import { useSession } from '@/lib/session';
import { formatPaisa } from '@/lib/money';
import { inDigits } from '@/lib/digits';
import { nextTime } from '@/lib/market-v2';

/** The Studio's small shared parts: sums and dates in the page's language, pills, tabs. */

const ZONE = 'Asia/Dhaka';

export function useSums() {
  const { t, locale } = useSession();
  const lang = locale === 'bn' ? 'bn-BD' : 'en-GB';
  const say = (options: Intl.DateTimeFormatOptions) => (iso: string) =>
    // A plain day ("2026-12-31") is that day in Dhaka, whatever the reader's clock.
    new Intl.DateTimeFormat(lang, { timeZone: ZONE, ...options }).format(new Date(iso.length === 10 ? `${iso}T12:00:00+06:00` : iso));
  // Bangla says the part of the day ("বিকাল ৪:২২"); the browser's own words mix in "PM".
  const sayTime = (options: Intl.DateTimeFormatOptions) =>
    locale === 'bn'
      ? (iso: string) => `${say(options)(iso)}, ${nextTime(iso, locale)}`
      : say({ ...options, hour: 'numeric', minute: '2-digit' });
  return {
    t,
    locale,
    money: (paisa: number) => formatPaisa(paisa, { locale }),
    /** +৳150, −৳7,200, ৳0. */
    signed: (paisa: number) => (paisa === 0 ? formatPaisa(0, { locale }) : `${paisa > 0 ? '+' : '−'}${formatPaisa(Math.abs(paisa), { locale })}`),
    num: (value: string | number) => inDigits(value, locale),
    /** A count with its commas: 1,240. */
    count: (value: number) => inDigits(value.toLocaleString('en-US'), locale),
    day: say({ day: 'numeric', month: 'short' }),
    dayMonth: say({ day: 'numeric', month: 'long' }),
    dayYear: say({ day: 'numeric', month: 'short', year: 'numeric' }),
    weekday: say({ weekday: 'short', day: 'numeric', month: 'short' }),
    fullDay: say({ weekday: 'long', day: 'numeric', month: 'long' }),
    month: say({ month: 'short' }),
    monthYear: say({ month: 'long', year: 'numeric' }),
    when: sayTime({ day: 'numeric', month: 'short' }),
    whenDay: sayTime({ weekday: 'short', day: 'numeric', month: 'long' }),
  };
}

export type PillTone = 'good' | 'wait' | 'brand' | 'bad' | 'plain';

/** A state in one or two words. The words say it; the colour only helps. */
export function Pill({ tone, children }: { tone: PillTone; children: ReactNode }) {
  return <span className={`sf-pill sf-pill--${tone}`}>{children}</span>;
}

export function Panel({ title, aside, children, className = '', testId, id }: { title?: string; aside?: ReactNode; children: ReactNode; className?: string; testId?: string; id?: string }) {
  return (
    <section className={`sf-card ${className}`} data-testid={testId} id={id}>
      {title ? (
        <div className="sf-head">
          <h2>{title}</h2>
          {aside}
        </div>
      ) : null}
      {children}
    </section>
  );
}

/** Nothing to show: says so, says when there will be, and where to go meanwhile. */
export function Nothing({ title, hint, children }: { title: string; hint?: string; children?: ReactNode }) {
  return (
    <div className="sf-none">
      <b>{title}</b>
      {hint ? <p>{hint}</p> : null}
      {children}
    </div>
  );
}

/** A block on its way, as tall as the real one so nothing below it moves. */
export function Holding({ height, label }: { height: number; label?: string }) {
  return <div className="sf-hold" style={{ minHeight: height }} aria-busy="true" aria-label={label} />;
}

/** A step's mark: ticked, or an empty ring. The words beside it say the same. */
export function Done({ done }: { done: boolean }) {
  return (
    <span className="sf-done" data-done={done} aria-hidden="true">
      {done ? (
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round">
          <path d="m5 12.5 4.5 4.5L19 7.5" />
        </svg>
      ) : null}
    </span>
  );
}

/** One of a few choices (period, chart type): buttons in one track. */
export function Switch<T extends string>({ label, options, value, onChange, testId }: { label: string; options: { value: T; label: string }[]; value: T; onChange: (value: T) => void; testId?: string }) {
  return (
    <div className="sf-switch" role="group" aria-label={label} data-testid={testId}>
      {options.map((option) => (
        <button key={option.value} type="button" aria-pressed={option.value === value} onClick={() => onChange(option.value)}>
          {option.label}
        </button>
      ))}
    </div>
  );
}

/**
 * What the address says and how to change it without asking the server again. A panel opened
 * here is a step in the browser's history: the phone's Back closes it.
 */
export function useAddress() {
  const pathname = usePathname();
  const params = useSearchParams();
  const opened = useRef(false);
  const go = useCallback(
    (changes: Record<string, string | null>, how: 'push' | 'replace') => {
      const next = new URLSearchParams(window.location.search);
      for (const [key, value] of Object.entries(changes)) {
        if (value === null) next.delete(key);
        else next.set(key, value);
      }
      const query = next.toString();
      window.history[how === 'push' ? 'pushState' : 'replaceState'](null, '', `${pathname}${query ? `?${query}` : ''}`);
    },
    [pathname],
  );
  const open = useCallback(
    (key: string, value = '1') => {
      opened.current = true;
      go({ [key]: value }, 'push');
    },
    [go],
  );
  const close = useCallback(
    (key: string) => {
      // Opened here: one step back. Opened by a link: the page stays, without it.
      if (opened.current) window.history.back();
      else go({ [key]: null }, 'replace');
      opened.current = false;
    },
    [go],
  );
  return { params, go, open, close };
}

/** A small picture of a product; without one, its first letter. */
export function Thumb({ url, name, size = 40 }: { url: string | null; name: string; size?: number }) {
  if (url) {
    // eslint-disable-next-line @next/next/no-img-element -- signed storage links, a few KB each
    return <img className="sf-thumb" src={url} alt="" loading="lazy" width={size} height={size} style={{ width: size, height: size }} />;
  }
  return (
    <span className="sf-thumb sf-thumb--none" style={{ width: size, height: size }} aria-hidden="true">
      {(name.trim()[0] ?? '?').toUpperCase()}
    </span>
  );
}

export function useTitle(): (row: { title_en: string | null; title_bn: string | null }) => string {
  const { locale } = useSession();
  return (row) => (locale === 'bn' ? row.title_bn : null) ?? row.title_en ?? row.title_bn ?? '';
}
