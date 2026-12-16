'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import Link from 'next/link';

import type { StringKey } from '@/lib/i18n';
import { useSession } from '@/lib/session';

export type DealTab = 'deals' | 'requests' | 'creators' | 'orders';

const TABS: { key: DealTab; href: string; label: StringKey }[] = [
  { key: 'deals', href: '/creators/deals', label: 'dt.deals' },
  { key: 'requests', href: '/creators/applications', label: 'dt.requests' },
  { key: 'creators', href: '/creators/contracts', label: 'dt.creators' },
  { key: 'orders', href: '/creators/deals?tab=orders', label: 'dt.orders' },
];

/** D10: Deals is one screen: Your deals · Requests · Creators · Orders from creators. */
export function DealTabs({ active, toShip }: { active: DealTab; toShip?: number }) {
  const { t } = useSession();
  return (
    <nav className="tabbar dealtabs" aria-label={t('nav.creatorDeals')} data-testid="deal-tabs">
      {TABS.map((tab) => (
        <Link
          key={tab.key}
          href={tab.href}
          className="tabbar__tab"
          aria-current={tab.key === active ? 'page' : undefined}
          aria-selected={tab.key === active}
        >
          {t(tab.label)}
          {tab.key === 'orders' && toShip ? <span className="dealtabs__count">{toShip}</span> : null}
        </Link>
      ))}
    </nav>
  );
}
