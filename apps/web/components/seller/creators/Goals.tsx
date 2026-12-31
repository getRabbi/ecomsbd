'use client';

import { useSums } from '@/components/studio/parts';
import { formatName } from '@/lib/channel';
import type { NetLocale } from '@/lib/network';
import { PAID_GOALS, SELL } from '@/lib/seller-find';

import { useTotals } from './FindCard';

const ICONS: Record<string, string> = {
  [SELL]: 'M4 7l8-4 8 4v10l-8 4-8-4zM4 7l8 4 8-4M12 11v10',
  SHORT_VIDEO: 'M7 3h10v18H7zM11 9l4 3-4 3z',
  DEDICATED_VIDEO: 'M3 6h13v12H3zM16 10l5-3v10l-5-3',
  LIVE_SELLING: 'M12 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM7 7a7 7 0 0 0 0 10M17 7a7 7 0 0 1 0 10',
  UGC_ASSET: 'M4 4h16v12H4zM8 20h8M12 16v4',
};

/** The short name of a goal; a format without a tile keeps the rate card's own name. */
export function useGoalName(): (goal: string) => string {
  const { t, locale } = useSums();
  return (goal) => ((PAID_GOALS as readonly string[]).includes(goal) || goal === SELL ? t(`s.find.goal.${goal as typeof SELL}`) : formatName(goal, locale as NetLocale));
}

/**
 * "What do you want?" (D8): the goal decides whose price the cards show, always with the fee
 * in it. With paid jobs off there is one goal, already chosen, and no locked ones (D9).
 */
export function Goals({ goal, hiring, prices, onPick }: { goal: string; hiring: boolean; prices: Record<string, number> | undefined; onPick: (goal: string) => void }) {
  const { t, money } = useSums();
  const name = useGoalName();
  const all = [SELL, ...PAID_GOALS, ...(goal === SELL || (PAID_GOALS as readonly string[]).includes(goal) ? [] : [goal])];
  const shown = hiring ? all : [SELL];
  const totals = useTotals(hiring && prices ? shown.filter((one) => prices[one]).map((one) => ({ any: prices[one]! })) : [], 'any');
  const line = (one: string) => {
    if (one === SELL) return t('mv.x.commission');
    const from = prices?.[one];
    if (from === undefined) return prices ? t('mv.x.noOne') : '';
    const total = totals?.[String(from)];
    return total === undefined ? '' : t('mv.x.from', { price: money(total) });
  };
  const inside = (one: string) => (
    <>
      <svg className="sf-wide" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d={ICONS[one] ?? ICONS.DEDICATED_VIDEO} />
      </svg>
      <span>
        <b>{name(one)}</b>
        <small className="sf-wide">{line(one) || '\u00a0'}</small>
      </span>
    </>
  );
  if (!hiring) {
    return (
      <div className="sl-goals" data-testid="goals">
        <p className="sl-goal" data-on>
          {inside(SELL)}
        </p>
      </div>
    );
  }
  return (
    <div className="sl-goals" role="group" aria-label={t('s.find.goals')} data-testid="goals">
      {shown.map((one) => (
        <button key={one} type="button" className="sl-goal" aria-pressed={one === goal} data-on={one === goal || undefined} onClick={() => onPick(one)}>
          {inside(one)}
        </button>
      ))}
    </div>
  );
}
