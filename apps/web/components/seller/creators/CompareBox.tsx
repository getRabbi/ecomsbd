'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';

import { Holding, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { percent } from '@/lib/channel';
import type { CompareCard } from '@/lib/hire-explore';
import { ratingText } from '@/lib/market-trust';
import { compareRows, shortCount, type CompareKey } from '@/lib/market-v2';
import type { NetLocale } from '@/lib/network';
import { pageHref, SELL } from '@/lib/seller-find';
import { useApi } from '@/lib/useApi';

const COLUMNS = { price: 's.find.payAll', views: 's.home.views', cpm: 's.find.per1000', arrive: 's.find.arrive', onTime: 's.home.onTime', rating: 'mv.x.row.rating' } as const;
type Column = keyof typeof COLUMNS;

/**
 * Up to four creators side by side: what they cost for this goal and what is measured about
 * them. Without a paid goal there is no price column (D9). The better number of a column is
 * green and says so.
 */
export function CompareBox({ handles, goal, onClear }: { handles: string[]; goal: string; onClear: () => void }) {
  const { t, locale, money } = useSums();
  const box = useRef<HTMLElement | null>(null);
  const [inView, setInView] = useState(true);
  const answer = useApi<{ items: CompareCard[] }>(handles.length > 1 ? `/creators/compare?ids=${handles.map(encodeURIComponent).join(',')}` : null);
  useEffect(() => {
    const node = box.current;
    if (!node) return undefined;
    const observer = new IntersectionObserver((entries) => setInView(entries.at(-1)?.isIntersecting ?? true));
    observer.observe(node);
    return () => observer.disconnect();
  }, [handles.length]);
  if (!handles.length) return null;

  const one = handles.length === 1;
  // The answer of the comparison before this one still has somebody who was taken out.
  const cards = (answer.data?.items ?? []).filter((card) => handles.includes(card.handle));
  const rows = new Map(compareRows(cards, goal).map((row) => [row.key as CompareKey, row]));
  const columns = (Object.keys(COLUMNS) as Column[]).filter((key) => (goal === SELL ? key !== 'price' && key !== 'cpm' : true));
  const text = (key: Column, value: number, card: CompareCard) =>
    key === 'price' || key === 'cpm' ? money(value) : key === 'views' ? shortCount(value, locale) : key === 'rating' ? ratingText(card.rating_avg ?? '', locale) : percent(value, locale as NetLocale);
  const missing = (key: Column) => t(key === 'price' || key === 'cpm' ? 's.find.askPrice' : key === 'views' ? 'mv.x.unknown' : 's.find.new');
  const title = one ? t('mv.x.onlyOne') : t('s.find.compareN', { n: handles.length });
  const clear = (
    <button type="button" className="sf-link" onClick={onClear}>
      {t('mv.x.clear')}
    </button>
  );
  return (
    <>
      <section ref={box} className="sf-card sl-compare" aria-label={t('mv.x.compareTitle')} data-testid="compare">
        <div className="sf-head">
          <h2 role="status">{title}</h2>
          {clear}
        </div>
        {answer.error && !one ? <ErrorState error={answer.error} onRetry={answer.reload} /> : null}
        {!one && !cards.length && !answer.error ? <Holding height={120} /> : null}
        {!one && cards.length ? (
          <>
            <table className="sl-table">
              <thead>
                <tr>
                  <th scope="col">{t('s.find.creator')}</th>
                  {columns.map((key) => (
                    <th key={key} scope="col">
                      {t(COLUMNS[key])}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {cards.map((card, i) => (
                  <tr key={card.handle}>
                    <th scope="row">
                      <Link href={pageHref(card.handle, goal)}>{card.display_name}</Link>
                    </th>
                    {columns.map((key) => {
                      const row = rows.get(key);
                      const value = row?.values[i] ?? null;
                      return (
                        <td key={key} data-label={t(COLUMNS[key])} data-best={row?.best[i] || undefined}>
                          {value === null ? <span className="sf-soft">{missing(key)}</span> : text(key, value, card)}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="sf-soft">{t('mv.x.green')}</p>
          </>
        ) : null}
      </section>
      {inView ? null : (
        <div className="mv-tray" data-testid="compare-tray">
          <span className="mv-tray__count" role="status">
            {title}
          </span>
          {one ? null : (
            <button type="button" className="mv-btn mv-btn--main" onClick={() => box.current?.scrollIntoView({ block: 'center' })}>
              {t('mv.x.compare')}
            </button>
          )}
          <button type="button" className="mv-link sl-trayclear" onClick={onClear}>
            {t('mv.x.clear')}
          </button>
        </div>
      )}
    </>
  );
}
