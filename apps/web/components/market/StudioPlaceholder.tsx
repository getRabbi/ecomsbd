'use client';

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
  level: 'nav.studioLevel',
  profile: 'nav.studioProfile',
};

/** Studio sections that arrive with later phases (deals M2, earnings M3-M4, inbox M2). */
export function StudioPlaceholder({ section }: { section?: string[] }) {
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
