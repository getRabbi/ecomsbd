'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import { useState } from 'react';

import { ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import { inDigits } from '@/lib/digits';
import type { StringKey } from '@/lib/i18n';
import { ratingText, type ReaderPage, type ReaderReview } from '@/lib/market-trust';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

import { useReviewer } from './CreatorCardV2';
import { Star } from './icons';

function Stars({ n }: { n: number }) {
  const { t, locale } = useSession();
  return (
    <span className="mv-stars" role="img" aria-label={t('mv.stars', { rating: inDigits(n, locale) })}>
      {[1, 2, 3, 4, 5].map((i) => (
        <Star key={i} size={16} on={i <= Math.round(n)} />
      ))}
    </span>
  );
}

/**
 * What the other side wrote after finished work: the average, the bars, what is said most,
 * then ten reviews at a time. Give it a `key` of the path.
 */
export function ReviewBlock({ path, title, none = 'mv.p.noReviews' }: { path: string; title: string; /** What an empty list says. */ none?: StringKey }) {
  const { t, locale } = useSession();
  const first = useApi<ReaderPage>(path);
  const [later, setLater] = useState<ReaderPage[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const summary = first.data?.summary;
  const pages = first.data ? [first.data, ...later] : [];
  const cursor = pages.at(-1)?.next_cursor;

  async function more() {
    setBusy(true);
    setError(null);
    try {
      const next = await api.get<ReaderPage>(path, { cursor });
      setLater((rows) => [...rows, next]);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section id="reviews" className="mv-panel mv-block" data-testid="reviews-block">
      <h2>{title}</h2>
      {first.error ? <ErrorState error={first.error} onRetry={first.reload} /> : null}
      {!first.data && !first.error ? <LoadingBlock rows={3} columns={1} /> : null}
      {summary && !summary.count ? <p className="mv-soft">{t(none)}</p> : null}
      {summary?.count ? (
        <>
          <div className="mv-rating">
            <span className="mv-row">
              <b className="mv-rating__avg">{ratingText(summary.rating_avg ?? '', locale)}</b>
              <span>
                <Stars n={Number(summary.rating_avg ?? 0)} />
                <span className="mv-soft">{t('mv.p.afterWork', { n: summary.count })}</span>
              </span>
            </span>
            <ul className="mv-bars">
              {[5, 4, 3, 2, 1].map((stars) => {
                const n = summary.bars[stars] ?? 0;
                return (
                  <li key={stars}>
                    <b>{inDigits(stars, locale)}</b>
                    <span className="mv-bars__track">
                      <span style={{ width: `${(n / summary.count) * 100}%` }} />
                    </span>
                    <span>{inDigits(n, locale)}</span>
                  </li>
                );
              })}
            </ul>
          </div>
          {summary.top_tags.length ? (
            <div className="mv-tags">
              {summary.top_tags.map(({ tag, count }) => (
                <span key={tag} className="mv-tag mv-tag--good">
                  {t(`trust.tag.${tag}` as StringKey)} <b>{inDigits(count, locale)}</b>
                </span>
              ))}
            </div>
          ) : null}
          <div>
            {pages.flatMap(({ items }, page) => items.map((review, at) => <Review key={`${page}-${at}`} review={review} />))}
          </div>
          {error ? <ErrorState error={error} /> : null}
          {cursor ? (
            <button type="button" className="mv-btn" disabled={busy} onClick={() => void more()}>
              {t('mv.p.moreReviews')}
            </button>
          ) : null}
        </>
      ) : null}
    </section>
  );
}

function Review({ review }: { review: ReaderReview }) {
  const { t } = useSession();
  const reviewer = useReviewer();
  return (
    <article className="mv-review">
      <div className="mv-row">
        <Stars n={review.stars} />
        <b>{reviewer(review)}</b>
      </div>
      {review.text ? <p className="breakall">{review.text}</p> : null}
      {review.text_hidden ? <p className="mv-soft">{t('trust.textHidden')}</p> : null}
      {review.tags.length ? (
        <div className="mv-tags">
          {review.tags.map((tag) => (
            <span key={tag} className="mv-tag">
              {t(`trust.tag.${tag}` as StringKey)}
            </span>
          ))}
        </div>
      ) : null}
      {review.reply ? (
        <p className="mv-note">
          <b>{t('mv.p.reply')}</b> {review.reply}
        </p>
      ) : null}
    </article>
  );
}
