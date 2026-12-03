'use client';

import { PageHeader } from '@/components/shell';
import { Card, EmptyState } from '@/components/ui';
import { useSession } from '@/lib/session';

/** Seller "Creators" sections still to come (§5.4). */
export default function CreatorsPlaceholderPage() {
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
