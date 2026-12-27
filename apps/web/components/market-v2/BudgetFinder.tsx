'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import Link from 'next/link';
import { useEffect, useId, useState } from 'react';

import { ErrorState } from '@/components/ui';
import { ApiError } from '@/lib/api';
import { BUDGET, shortCount, type BudgetAnswer } from '@/lib/market-v2';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

import { creatorHref, useFormatLabel } from './CreatorCardV2';
import { Photo } from './Face';

/** The slider rests this long before the API is asked again. */
const REST_MS = 350;

/** "What can your budget get?": at most three creators, each with the fee in the price (D10). */
export function BudgetFinder() {
  const { t, locale } = useSession();
  const formatLabel = useFormatLabel();
  const id = useId();
  const [taka, setTaka] = useState<number>(BUDGET.start);
  const [asked, setAsked] = useState<number>(BUDGET.start);
  useEffect(() => {
    const timer = setTimeout(() => setAsked(taka), REST_MS);
    return () => clearTimeout(timer);
  }, [taka]);
  const answer = useApi<BudgetAnswer>('/creators/budget', { amount_paisa: asked * 100 });
  // An older API has no budget read yet.
  if (answer.error instanceof ApiError && answer.error.status === 404) return null;
  const items = answer.data?.items ?? [];
  return (
    <section className="mv-panel mv-budget" data-testid="budget-finder">
      <h2>{t('mv.b.title')}</h2>
      <div>
        <div className="mv-budget__top">
          <label htmlFor={id}>{t('mv.b.label')}</label>
          <output className="mv-budget__sum" htmlFor={id}>
            {formatPaisa(taka * 100, { locale })}
          </output>
        </div>
        <input
          id={id}
          type="range"
          min={BUDGET.min}
          max={BUDGET.max}
          step={BUDGET.step}
          value={taka}
          aria-valuetext={formatPaisa(taka * 100, { locale })}
          onChange={(event) => setTaka(Number(event.target.value))}
        />
      </div>
      <div className="mv-budget__rows" aria-live="polite" aria-busy={answer.refreshing || taka !== asked}>
        {answer.error ? <ErrorState error={answer.error} onRetry={answer.reload} /> : null}
        {!answer.data && !answer.error ? [0, 1, 2].map((i) => <span key={i} className="mv-budget__row" aria-hidden="true" />) : null}
        {items.map(({ creator, package: pack, median_views: views, quote }) => (
          <Link key={creator.handle} href={creatorHref(creator.handle, pack.id)} className="mv-budget__row">
            <span className="mv-thumb">
              <Photo name={creator.display_name} url={creator.avatar_urls[0] ?? null} niche={creator.niches[0]} />
            </span>
            <span className="mv-grow">
              <b>{t('mv.b.by', { format: pack.title ?? formatLabel(pack.format), name: creator.display_name })}</b>
              {views ? <span>{t('mv.b.views', { n: shortCount(views, locale) })}</span> : null}
            </span>
            <b className="mv-budget__price" title={t('mv.b.total', { n: formatPaisa(quote.seller_total_paisa, { locale }) })}>
              {formatPaisa(quote.seller_total_paisa, { locale })}
            </b>
          </Link>
        ))}
        {answer.data && !items.length ? <p>{t('mv.b.none')}</p> : null}
      </div>
      <p className="mv-budget__note">{t('mv.b.note')}</p>
    </section>
  );
}
