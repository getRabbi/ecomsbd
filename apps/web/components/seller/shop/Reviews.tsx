'use client';

import { useState } from 'react';

import { AnswerReview, PendingReviews, ReviewList, SellerBadgesCard, who } from '@/components/market/TrustViews';
import { Face } from '@/components/market-v2/Face';
import { Holding, Nothing, Panel, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { ratingText, type ReviewView, type SellerTrust } from '@/lib/market-trust';
import { useApi } from '@/lib/useApi';

/** What creators wrote about the shop, each with one answer; under it what the shop wrote. */
export function Reviews() {
  const { t, locale, monthYear } = useSums();
  const received = useApi<{ items: ReviewView[] }>('/market/reviews', { scope: 'received' });
  const trust = useApi<SellerTrust>('/market/trust');
  const [written, setWritten] = useState(0);
  const items = received.data?.items ?? [];
  // The one to answer first: the least happy creator without an answer.
  const first = items.filter((review) => review.can_reply && review.stars < 5).sort((a, b) => a.stars - b.stars)[0]?.id;
  const rating = trust.data?.rating_avg ?? trust.data?.rating;
  return (
    <div className="sf-block" id="reviews" data-testid="shop-reviews">
      <PendingReviews side="SELLER" quiet onWritten={() => setWritten((n) => n + 1)} />
      <Panel
        title={t('s.shop.reviews')}
        aside={
          rating && trust.data?.reviews ? (
            <span className="sl-soft">{t('s.shop.reviewsN', { rating: ratingText(rating, locale), n: trust.data.reviews })}</span>
          ) : undefined
        }
      >
        {received.error ? <ErrorState error={received.error} onRetry={received.reload} /> : null}
        {!received.data && !received.error ? <Holding height={140} /> : null}
        {received.data && !items.length ? <Nothing title={t('s.shop.noReviews')} hint={t('s.shop.noReviewsHint')} /> : null}
        {items.length ? (
          <ul className="sl-reviews">
            {items.map((review) => (
              <li key={review.id} data-first={review.id === first || undefined}>
                <Face name={review.counterpart?.name || '?'} url={null} size={42} />
                <div className="sl-reviews__words">
                  <p>
                    <b>{who(review.counterpart)}</b> <span className="sl-soft">{t('s.shop.stars', { n: review.stars, month: monthYear(review.submitted_at) })}</span>
                  </p>
                  {review.text ? <p className="breakall">{review.text}</p> : null}
                  {review.moderation === 'TEXT_HIDDEN' ? <p className="sl-soft">{t('trust.textHidden')}</p> : null}
                  {review.reported ? <p className="sl-soft">{t('trust.reported')}</p> : null}
                  {review.reply ? (
                    <p className="sl-reviews__reply breakall">
                      <b>{t('s.shop.answered')}</b> {review.reply.text}
                    </p>
                  ) : null}
                  <AnswerReview review={review} onChanged={received.reload} />
                </div>
              </li>
            ))}
          </ul>
        ) : null}
      </Panel>
      <details className="sf-card sl-more">
        <summary>{t('s.shop.written')}</summary>
        <ReviewList key={`given-${written}`} scope="given" />
      </details>
      {trust.data?.kind === 'SELLER' ? (
        <details className="sf-card sl-more">
          <summary>{t('s.shop.badges')}</summary>
          <SellerBadgesCard trust={trust.data} />
        </details>
      ) : null}
    </div>
  );
}
