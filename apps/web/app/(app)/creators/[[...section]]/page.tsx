'use client';

import { PageHeader } from '@/components/shell';
import { Card, EmptyState } from '@/components/ui';
import { useSession } from '@/lib/session';

/**
 * The seller's "Creators" section (spec §5.4). V5 WP-M0.5 ships the door
 * only: the sidebar offers it to a shop whose market is on, and every
 * `/creators/...` path lands here until the M1 screens replace it.
 */
export default function CreatorsPage() {
  const { t } = useSession();
  return (
    <>
      <PageHeader title={t('nav.creators')} subtitle={t('mkt.creatorsSubtitle')} />
      <div className="content">
        <Card>
          <EmptyState title={t('mkt.soonTitle')} hint={t('mkt.soonCreators')} />
        </Card>
      </div>
    </>
  );
}
