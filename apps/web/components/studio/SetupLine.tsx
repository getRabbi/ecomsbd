'use client';

import '@/lib/studio-final-register';
import './studio.css';
import Link from 'next/link';
import { useEffect, useState, useSyncExternalStore } from 'react';

import { verificationState, type NetworkAccess } from '@/lib/personas';
import { readPref, writePref } from '@/lib/prefs';
import { shownFirst } from '@/lib/standing';
import { hideUntil, SAID, setupLine, setupPref, showSetup, type SetupKey, type SetupLine as LineOf, type SetupStep } from '@/lib/setup-line';

import { useSums } from './parts';

/** Where a step is done; the first questions are no step of the API. */
const never = () => () => undefined;

/** Whether the line shows now: its × hides it for a week on this device, "complete" is said once. */
export function useSetupShown(line: Pick<LineOf, 'kind'> | null, key: string, change: boolean) {
  const [now] = useState(() => Date.now());
  const [gone, setGone] = useState(false);
  // Read once: "complete" is written down while it is shown, and stays for this visit.
  const [pref] = useState(() => (typeof window === 'undefined' ? null : readPref(key)));
  const inBrowser = useSyncExternalStore(never, () => true, () => false);
  const shown = line !== null && inBrowser && !gone && showSetup(line, pref, change, now);
  const complete = shown && !change && line.kind === 'complete';
  useEffect(() => {
    if (complete) writePref(key, SAID);
  }, [complete, key]);
  return {
    shown,
    close: () => setGone(true),
    hide: () => {
      writePref(key, hideUntil(Date.now()));
      setGone(true);
    },
  };
}

export function HideButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button type="button" className="sf-x" aria-label={label} title={label} onClick={onClick} data-testid="setup-hide">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
        <path d="M18 6 6 18M6 6l12 12" />
      </svg>
    </button>
  );
}

/**
 * The one line on top of Home (D13): how far the creator's own account is, the next thing to
 * do and three small ones. Its × hides it for a week on this device; an account that needs a
 * change brings it back at once. When all is done it says so once.
 */
export function SetupLine({ access, basics, tenantId }: { access: NetworkAccess; basics: boolean; tenantId: string }) {
  const { t, num } = useSums();
  const first = shownFirst(access);
  const line = access.setup ? setupLine(access.setup, basics, first) : null;
  const change = verificationState(access) === 'NEEDS_CHANGES';
  const { shown, close, hide } = useSetupShown(line, setupPref(tenantId), change);
  if (!line || !shown) return null;

  const { score } = line;
  const main = change ? null : line.main;
  // What shops cannot find them without says so, on a phone too.
  const why = main && first.includes(main.key) ? t(`sd.why.${main.key as 'photo' | 'channel' | 'blue_tick'}`) : null;
  const body = change
    ? (access.verification?.reason ?? access.reason ?? '')
    : line.kind === 'complete'
      ? t('su.completeLine')
      : main
        ? (why ?? t(`su.line.${main.key}`))
        : t('su.waiting');
  return (
    <section className="sf-setup" aria-label={t('su.label')} data-testid="setup-line" data-kind={change ? 'change' : line.kind}>
      <span className="sf-ring" style={{ '--score': score } as React.CSSProperties} aria-hidden="true">
        <span className="sf-narrow">{num(score)}</span>
      </span>
      <p className="sf-setup__words">
        <b>{change ? t('su.changes') : line.kind === 'complete' ? t('su.complete') : t('su.done', { n: score })}</b> <span>{body}</span>
        {line.kind === 'todo' && !change ? <span className="sf-narrow">{why ?? t('su.left', { n: line.left })}</span> : null}
      </p>
      {change ? null : (
        <span className="sf-setup__small">
          {line.small.map((step) => (
            <Small key={step.key} step={step} />
          ))}
        </span>
      )}
      {change ? (
        <Link className="sf-btn sf-btn--main" href="/studio/settings?s=verification">
          {t('su.changesFix')}
        </Link>
      ) : main ? (
        <Link className="sf-btn sf-btn--main" href={main.href} data-step={main.key}>
          {t(`su.go.${main.key}`)}
        </Link>
      ) : null}
      {change ? null : line.kind === 'complete' ? (
        <button type="button" className="sf-btn" onClick={close}>
          {t('su.ok')}
        </button>
      ) : (
        <HideButton label={t('su.hide')} onClick={hide} />
      )}
    </section>
  );
}

/** A step for later, with what it adds. A locked one (the blue tick) is a word, not a link. */
function Small({ step }: { step: SetupStep }) {
  const { t, num } = useSums();
  const body = (
    <>
      {t(`su.short.${step.key as Exclude<SetupKey, 'basics'>}`)} <b>+{num(step.gain)}%</b>
    </>
  );
  return step.locked ? <span className="sf-chip">{body}</span> : (
    <Link className="sf-chip" href={step.href}>
      {body}
    </Link>
  );
}
