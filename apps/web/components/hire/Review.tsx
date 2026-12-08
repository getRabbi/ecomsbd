'use client';

import { useState } from 'react';

import { ReviewForm, ReviewItem } from '@/components/market/TrustViews';
import { Card } from '@/components/ui';
import type { HireWithWork } from '@/lib/hire-deliver';
import { HIRE_REVIEW_TAGS, reviewLine } from '@/lib/hire-review';
import type { StringKey } from '@/lib/i18n';
import { useSession } from '@/lib/session';

/** V6 WP-H6.1: both sides review a settled hire; neither reads the other's first. */
export function HireReviewCard({ hire, onChanged }: { hire: HireWithWork; onChanged: () => void }) {
  const { t } = useSession();
  const [writing, setWriting] = useState(false);
  const review = hire.review;
  const line = reviewLine(review);
  if (!review || !line) return null;
  return (
    <Card title={t('hire.rv.title')} hint={t(line.key as StringKey, { n: line.n })}>
      {review.enabled && review.can_write && !writing ? (
        <button type="button" className="btn btn--primary" onClick={() => setWriting(true)}>
          {t('trust.reviews.write')}
        </button>
      ) : null}
      {writing && review.can_write ? (
        <ReviewForm
          tags={HIRE_REVIEW_TAGS[hire.side]}
          path={`/hires/${hire.id}/review`}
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
              <ReviewItem review={row} />
            </ul>
          </div>
        ) : null;
      })}
    </Card>
  );
}
