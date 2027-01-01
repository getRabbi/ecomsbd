'use client';

import Link from 'next/link';
import { useState } from 'react';

import { PendingReviews, ReviewList } from '@/components/market/TrustViews';
import { PageHeader } from '@/components/shell';
import { useSession } from '@/lib/session';

/** Studio "Reviews": deals and hires to review, reviews received and written. */
export default function StudioReviewsPage() {
  const { t } = useSession();
  const [written, setWritten] = useState(0);
  return (
    <>
      <PageHeader title={t('nav.reviews')} subtitle={t('trust.studio.reviews')} />
      <div className="content">
        <PendingReviews side="CREATOR" onWritten={() => setWritten((n) => n + 1)} />
        <div className="grid2">
          <ReviewList
            key={`received-${written}`}
            scope="received"
            emptyHint={t('trust.reviews.receivedHint')}
            emptyAction={
              <Link className="btn btn--sm" href="/studio/work">
                {t('nav.myWork')}
              </Link>
            }
          />
          <ReviewList key={`given-${written}`} scope="given" />
        </div>
      </div>
    </>
  );
}
