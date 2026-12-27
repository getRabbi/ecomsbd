'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import type { ReactNode } from 'react';

import { useSession } from '@/lib/session';

import { Line, TICK } from './icons';

/**
 * The frame of the picks of the day, one at a time: the dots are the real number of them,
 * and after the last one it says when new ones come. Nothing counts down (D9).
 */
export function Deck({
  testId,
  title,
  where,
  ids,
  at,
  next,
  onAgain,
  children,
}: {
  testId: string;
  title: string;
  /** "Deal 2 of 5", for who does not see the dots. */
  where: string;
  ids: string[];
  at: number;
  next: string;
  onAgain: () => void;
  /** The pick at `at`; nothing after the last one. */
  children: ReactNode;
}) {
  const { t } = useSession();
  return (
    <section className="mv-panel mv-deck" data-testid={`${testId}-deck`}>
      <div className="mv-head">
        <h2>{title}</h2>
        <span className="mv-dots" role="img" aria-label={where}>
          {ids.map((id, i) => (
            <span key={id} data-on={i < at ? 'past' : i === at ? 'now' : undefined} />
          ))}
        </span>
      </div>
      {children ?? (
        <div className="mv-deck__end" data-testid={`${testId}-end`}>
          <span className="mv-round mv-round--good">
            <Line d={TICK} size={30} width={2.6} />
          </span>
          <b>{t('mv.m.done', { n: ids.length })}</b>
          <span className="mv-soft">{next}</span>
          <button type="button" className="mv-btn" onClick={onAgain}>
            {t('mv.m.again')}
          </button>
        </div>
      )}
    </section>
  );
}
