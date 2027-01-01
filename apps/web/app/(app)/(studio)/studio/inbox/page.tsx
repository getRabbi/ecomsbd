'use client';

import '@/lib/studio-final-register';
import '@/lib/studio-work-register';
import '@/components/studio/studio.css';
import { Suspense } from 'react';

import { DealInbox } from '@/components/market/DealInbox';
import { PageHeader } from '@/components/shell';
import { useSession } from '@/lib/session';

/** The creator's deal chats (V5 §5.3.8). */
export default function StudioInboxPage() {
  const { t } = useSession();
  return (
    <>
      <PageHeader title={t('nav.messages')} />
      <div className="content sf-page">
        <Suspense fallback={null}>
          <DealInbox base="/studio/inbox" />
        </Suspense>
      </div>
    </>
  );
}
