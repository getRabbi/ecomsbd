'use client';

import { Suspense } from 'react';

import { DealInbox } from '@/components/market/DealInbox';
import { PageHeader } from '@/components/shell';
import { useSession } from '@/lib/session';

/** The creator's deal chats (V5 §5.3.8). */
export default function StudioInboxPage() {
  const { t } = useSession();
  return (
    <>
      <PageHeader title={t('deal.inbox.title')} subtitle={t('mkt.studioSubtitle')} />
      <div className="content">
        <Suspense fallback={null}>
          <DealInbox base="/studio/inbox" />
        </Suspense>
      </div>
    </>
  );
}
