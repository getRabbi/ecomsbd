'use client';

import Link from 'next/link';

import type { StringKey } from '@/lib/i18n';
import { useSession } from '@/lib/session';

export type CreatorTab = 'search' | 'recommended' | 'shortlists';

const TABS: { key: CreatorTab; href: string; label: StringKey }[] = [
  { key: 'search', href: '/creators/explore', label: 'ct.search' },
  { key: 'recommended', href: '/creators/explore?tab=recommended', label: 'ct.recommended' },
  { key: 'shortlists', href: '/creators/explore?tab=shortlists', label: 'ct.shortlists' },
];

/** `?tab=` of `/creators/explore` → the tab; anything else is Search. */
export function creatorTab(value: string | null | undefined): CreatorTab {
  return value === 'recommended' || value === 'shortlists' ? value : 'search';
}

/** D9: Creators is one screen: Search · Recommended for your deals · Shortlists (count). */
export function CreatorTabs({ active, saved }: { active: CreatorTab; saved?: number }) {
  const { t } = useSession();
  return (
    <nav className="tabbar dealtabs" aria-label={t('nav.creators')} data-testid="creator-tabs">
      {TABS.map((tab) => (
        <Link
          key={tab.key}
          href={tab.href}
          className="tabbar__tab"
          aria-current={tab.key === active ? 'page' : undefined}
          aria-selected={tab.key === active}
        >
          {t(tab.label)}
          {tab.key === 'shortlists' && saved ? <span className="dealtabs__count">{saved}</span> : null}
        </Link>
      ))}
    </nav>
  );
}
