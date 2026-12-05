'use client';

import { useState } from 'react';

import { PendingReviews, ReviewList, SellerBadgesCard } from '@/components/market/TrustViews';
import { PageHeader } from '@/components/shell';
import { ErrorState } from '@/components/ui';
import type { SellerTrust } from '@/lib/market-trust';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/** Seller "Reviews & badges" (V5 §5.4 item 8, WP-M6.1): the shop's badges and
 * what each needs, deals to review, reviews from creators and the shop's own. */
export default function CreatorsReviewsPage() {
  const { t } = useSession();
  const trust = useApi<SellerTrust>('/market/trust');
  const [written, setWritten] = useState(0);
  return (
    <>
      <PageHeader title={t('trust.seller.title')} subtitle={t('trust.seller.subtitle')} />
      <div className="content">
        {trust.error ? <ErrorState error={trust.error} onRetry={trust.reload} /> : null}
        {trust.data?.kind === 'SELLER' ? <SellerBadgesCard trust={trust.data} /> : null}
        <PendingReviews side="SELLER" onWritten={() => setWritten((n) => n + 1)} />
        <div className="grid2">
          <ReviewList key={`received-${written}`} scope="received" />
          <ReviewList key={`given-${written}`} scope="given" />
        </div>
      </div>
    </>
  );
}
