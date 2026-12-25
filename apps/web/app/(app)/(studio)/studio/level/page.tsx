'use client';

import Link from 'next/link';

import { CreatorLevelCard, LeaderboardCard } from '@/components/market/TrustViews';
import { Leaderboard } from '@/components/hire/Growth';
import { ReferralCard } from '@/components/market/ReferralCard';
import { PageHeader } from '@/components/shell';
import { ErrorState, LoadingBlock } from '@/components/ui';
import type { CreatorTrust } from '@/lib/market-trust';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/** Studio "Level" (V5 §5.3 item 10, WP-M6.1): level and what it unlocks, the leaderboard,
 * the invite link and its boost (WP-M6.3). The reviews are on their own page. */
export default function StudioLevelPage() {
  const { t } = useSession();
  const trust = useApi<CreatorTrust>('/market/trust');
  return (
    <>
      <PageHeader
        title={t('trust.studio.title')}
        subtitle={t('trust.studio.subtitle')}
        actions={
          <Link className="btn" href="/studio/reviews">
            {t('trust.studio.toReviews')}
          </Link>
        }
      />
      <div className="content">
        {trust.error ? <ErrorState error={trust.error} onRetry={trust.reload} /> : null}
        <div className="grid2">
          {trust.data?.kind === 'CREATOR' ? <CreatorLevelCard trust={trust.data} /> : null}
          {!trust.data && !trust.error ? <LoadingBlock rows={3} columns={2} /> : null}
          <LeaderboardCard />
          <Leaderboard />
        </div>
        <ReferralCard />
      </div>
    </>
  );
}
