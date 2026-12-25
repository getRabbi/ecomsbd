'use client';

import { usePathname } from 'next/navigation';
import type { ReactNode } from 'react';

import { NetworkGate } from '@/components/network/Access';
import type { NetworkFeature } from '@/lib/features';
import { useShop } from '@/lib/shop';

type Screen = 'deals' | 'campaigns' | 'hires' | 'messages' | 'payments';

const FEATURE: Record<Screen, NetworkFeature> = { deals: 'deals', campaigns: 'campaigns', hires: 'direct_hire', messages: 'deals', payments: 'deals' };

/**
 * WP "Two personas": which capability a seller's creator screen needs. Explore
 * and a creator's profile are browsing (open before approval); every other
 * screen answers only with network access, so until then it shows an honest
 * empty state with "Request network access" instead of an API error.
 */
function needs(pathname: string): { screen: Screen; hire: boolean } | null {
  const path = pathname.replace(/\/+$/, '');
  if (path === '/creators') return null; // redirects to Explore
  // R2 R3: the shop profile and Settings (with verification) are built before verification.
  if (
    path.startsWith('/creators/explore') ||
    path.startsWith('/creators/profile') ||
    path.startsWith('/creators/account') ||
    path.startsWith('/creators/settings') ||
    path.startsWith('/creators/shop-profile')
  ) {
    return null;
  }
  // A listing is drafted on this device before verification; only publishing needs it.
  if (path === '/creators/deals/new') return null;
  if (path.startsWith('/creators/campaigns')) return { screen: 'campaigns', hire: true };
  if (path.startsWith('/creators/hires') || path.startsWith('/creators/hire')) return { screen: 'hires', hire: true };
  if (path.startsWith('/creators/inbox')) return { screen: 'messages', hire: false };
  // R2 F4: Payments (and its disputes) say what they are, not "Deals".
  if (path.startsWith('/creators/money') || path.startsWith('/creators/disputes')) return { screen: 'payments', hire: false };
  return { screen: 'deals', hire: false };
}

export default function CreatorsLayout({ children }: { children: ReactNode }) {
  const pathname = usePathname() ?? '/creators';
  const { me } = useShop();
  const need = needs(pathname);
  // A shop that already has hires sees them, also after paid work is switched off for it.
  if (!need || (pathname.startsWith('/creators/hires') && me?.hires_open)) return <>{children}</>;
  return (
    <NetworkGate feature={FEATURE[need.screen]} screen={need.screen}>
      {children}
    </NetworkGate>
  );
}
