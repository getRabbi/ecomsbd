'use client';

import Link from 'next/link';
import { useEffect, useRef } from 'react';

import { SECTION_TABS, type SectionName } from '@/lib/section-nav';
import { useSession } from '@/lib/session';

/** Q-7: the screens of a Studio section (Profile, My work), always one tap away. */
export function SectionTabs({ section, pathname }: { section: SectionName; pathname: string }) {
  const { t } = useSession();
  const nav = useRef<HTMLElement>(null);
  // On a phone the row scrolls: bring the open screen's tab into view.
  useEffect(() => {
    nav.current?.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'center' });
  }, []);
  return (
    <nav ref={nav} className="tabbar dealtabs" aria-label={t(section === 'profile' ? 'nav.profile' : 'nav.myWork')} data-testid="section-tabs">
      {SECTION_TABS[section].map((tab) => (
        <Link key={tab.href} href={tab.href} className="tabbar__tab" aria-current={tab.href === pathname.replace(/\/+$/, '') ? 'page' : undefined}>
          {t(tab.label)}
        </Link>
      ))}
    </nav>
  );
}
