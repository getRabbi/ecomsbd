'use client';

import { use } from 'react';

import { PageHeader } from '@/components/shell';
import { Card, EmptyState } from '@/components/ui';
import type { StringKey } from '@/lib/i18n';
import { studioSection, type StudioSection } from '@/lib/market';
import { useSession } from '@/lib/session';

const TITLES: Record<StudioSection, StringKey> = {
  '': 'nav.studioFeed',
  deals: 'nav.studioDeals',
  earnings: 'nav.studioEarnings',
  inbox: 'nav.studioInbox',
  profile: 'nav.studioProfile',
};

/**
 * The creator Studio (spec §5.3). V5 WP-M0.5 ships its navigation and this
 * placeholder for every section; the M1-M5 screens replace it.
 */
export default function StudioPage({ params }: { params: Promise<{ section?: string[] }> }) {
  const { section } = use(params);
  const { t } = useSession();
  const current = studioSection(section);
  return (
    <>
      <PageHeader title={`${t('mkt.studioTitle')} · ${t(TITLES[current])}`} subtitle={t('mkt.studioSubtitle')} />
      <div className="content">
        <Card>
          <EmptyState title={t('mkt.soonTitle')} hint={t('mkt.soonStudio')} />
        </Card>
      </div>
    </>
  );
}
