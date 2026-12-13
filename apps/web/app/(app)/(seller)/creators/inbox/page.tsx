'use client';

import { Suspense } from 'react';

import { DealInbox } from '@/components/market/DealInbox';
import { PageHeader } from '@/components/shell';
import { useSession } from '@/lib/session';

/** The seller's chats with creators (V5 §5.4). */
export default function CreatorsInboxPage() {
  const { t } = useSession();
  return (
    <>
      <PageHeader title={t('deal.seller.inbox')} subtitle={t('mkt.creatorsSubtitle')} />
      <div className="content">
        <Suspense fallback={null}>
          <DealInbox base="/creators/inbox" />
        </Suspense>
      </div>
    </>
  );
}
