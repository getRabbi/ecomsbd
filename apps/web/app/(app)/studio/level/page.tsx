'use client';

import { useState } from 'react';

import {
  CreatorLevelCard,
  LeaderboardCard,
  PendingReviews,
  ReviewList,
} from '@/components/market/TrustViews';
import { PageHeader } from '@/components/shell';
import { ErrorState } from '@/components/ui';
import type { CreatorTrust } from '@/lib/market-trust';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/** Studio "Level & reviews" (V5 §5.3 item 10, WP-M6.1): level and what it
 * unlocks, reviews to write, reviews received and written, the leaderboard. */
export default function StudioLevelPage() {
  const { t } = useSession();
  const trust = useApi<CreatorTrust>('/market/trust');
  const [written, setWritten] = useState(0);
  return (
    <>
      <PageHeader title={t('trust.studio.title')} subtitle={t('trust.studio.subtitle')} />
      <div className="content">
        {trust.error ? <ErrorState error={trust.error} onRetry={trust.reload} /> : null}
        <div className="grid2">
          {trust.data?.kind === 'CREATOR' ? <CreatorLevelCard trust={trust.data} /> : null}
          <LeaderboardCard />
        </div>
        <PendingReviews side="CREATOR" onWritten={() => setWritten((n) => n + 1)} />
        <div className="grid2">
          <ReviewList key={`received-${written}`} scope="received" />
          <ReviewList key={`given-${written}`} scope="given" />
        </div>
      </div>
    </>
  );
}
