'use client';

import { useState } from 'react';

import { ReviewForm, ReviewItem } from '@/components/market/TrustViews';
import { Card, ErrorState, LoadingBlock } from '@/components/ui';
import type { HireWithWork } from '@/lib/hire-deliver';
import { HIRE_REVIEW_TAGS, reviewLine, type HireReview } from '@/lib/hire-review';
import type { StringKey } from '@/lib/i18n';
import { REVIEW_TAGS, type ContractReview, type Side } from '@/lib/market-trust';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/** The two reviews of one hire or deal: neither side reads the other's first. */
function Reviews({
  review,
  tags,
  path,
  subject,
  onChanged,
}: {
  review: HireReview;
  tags: readonly string[];
  path: string;
  subject?: { contract_id: string };
  onChanged: () => void;
}) {
  const { t } = useSession();
  const [writing, setWriting] = useState(false);
  return (
    <>
      {review.enabled && review.can_write && !writing ? (
        <button type="button" className="btn btn--primary" onClick={() => setWriting(true)}>
          {t('trust.reviews.write')}
        </button>
      ) : null}
      {writing && review.can_write ? (
        <ReviewForm
          tags={tags}
          path={path}
          subject={subject}
          onCancel={() => setWriting(false)}
          onDone={() => {
            setWriting(false);
            onChanged();
          }}
        />
      ) : null}
      {(['mine', 'theirs'] as const).map((whose) => {
        const row = review[whose];
        return row ? (
          <div key={whose} className="stack">
            <strong>{t(whose === 'mine' ? 'hire.rv.mine' : 'hire.rv.received')}</strong>
            <ul style={{ listStyle: 'none', margin: 0, padding: 0 }}>
              <ReviewItem review={row} onChanged={onChanged} />
            </ul>
          </div>
        ) : null;
      })}
    </>
  );
}

/** V6 WP-H6.1: both sides review a hire once its money is settled, or it was called off after the start. */
export function HireReviewCard({ hire, onChanged }: { hire: HireWithWork; onChanged: () => void }) {
  const { t } = useSession();
  const line = reviewLine(hire.review);
  if (!hire.review || !line) return null;
  return (
    <Card title={t('hire.rv.title')} hint={t(line.key as StringKey, { n: line.n })}>
      <Reviews review={hire.review} tags={HIRE_REVIEW_TAGS[hire.side]} path={`/hires/${hire.id}/review`} onChanged={onChanged} />
    </Card>
  );
}

/** The same for a deal; read when the reader opens it. */
export function DealReview({ contractId, side }: { contractId: string; side: Side }) {
  const { t } = useSession();
  const answer = useApi<ContractReview>(`/market/contracts/${contractId}/review`);
  if (answer.error) return <ErrorState error={answer.error} onRetry={answer.reload} />;
  if (!answer.data) return <LoadingBlock rows={1} columns={1} />;
  const review = { ...answer.data, enabled: answer.data.enabled ?? false };
  const line = reviewLine(review);
  return (
    <div className="stack" data-testid="deal-review">
      <p className="card__hint">
        {line ? t(line.key as StringKey, { n: line.n }) : t(review.enabled ? 'trust.deal.notYet' : 'trust.reviews.off')}
      </p>
      {line ? (
        <Reviews review={review} tags={REVIEW_TAGS[side]} path="/market/reviews" subject={{ contract_id: contractId }} onChanged={answer.reload} />
      ) : null}
    </div>
  );
}
