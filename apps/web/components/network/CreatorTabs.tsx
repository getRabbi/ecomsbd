'use client';

import Link from 'next/link';

import type { StringKey } from '@/lib/i18n';
import { creatorsTab, type CreatorsTab } from '@/lib/seller-feed';
import { useSession } from '@/lib/session';

export type CreatorTab = CreatorsTab;

const TABS: { key: CreatorTab; href: string; label: StringKey }[] = [
  { key: 'for_you', href: '/creators/explore', label: 'sf.tab.for_you' },
  { key: 'following', href: '/creators/explore?tab=following', label: 'sf.tab.following' },
  { key: 'new', href: '/creators/explore?tab=new', label: 'sf.tab.new' },
  { key: 'saved', href: '/creators/explore?tab=saved', label: 'sf.tab.saved' },
  { key: 'search', href: '/creators/explore?tab=search', label: 'sf.tab.search' },
  { key: 'shortlists', href: '/creators/explore?tab=shortlists', label: 'ct.shortlists' },
];

/** `?tab=` of `/creators/explore` → the tab. The feed's For you is the default; the old
 * `?tab=recommended` folds into it (M1). */
export function creatorTab(value: string | null | undefined): CreatorTab {
  return creatorsTab(value);
}

/** M1 (was D9): Creators opens on a feed: For you · Following · New creators · Saved, then
 * Search all (the grid with its filters) and Shortlists (count). */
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
