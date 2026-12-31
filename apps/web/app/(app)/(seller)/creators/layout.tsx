'use client';

import { usePathname } from 'next/navigation';
import type { ReactNode } from 'react';

import { NetworkGate } from '@/components/network/Access';
import type { NetworkFeature } from '@/lib/features';
import { useShop } from '@/lib/shop';

type Screen = 'work' | 'orders' | 'campaigns' | 'hires' | 'messages' | 'payments';

const FEATURE: Record<Screen, NetworkFeature> = { work: 'deals', orders: 'deals', campaigns: 'campaigns', hires: 'direct_hire', messages: 'deals', payments: 'deals' };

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
    path.startsWith('/creators/shop-profile') ||
    // What ecomsbd costs is no secret to a shop that is not verified yet.
    path.startsWith('/creators/plan') ||
    // Work asks for itself: its jobs and its products are two features.
    path.startsWith('/creators/work')
  ) {
    return null;
  }
  // A product is drafted on this device before verification; only publishing needs it.
  if (path === '/creators/deals/new') return null;
  if (path.startsWith('/creators/work?tab=jobs&show=briefs')) return { screen: 'campaigns', hire: true };
  if (path.startsWith('/creators/work?tab=jobs')) return { screen: 'hires', hire: true };
  if (path.startsWith('/creators/inbox')) return { screen: 'messages', hire: false };
  // R2 F4: Payments (and its problems) say what they are.
  if (path.startsWith('/creators/money')) return { screen: 'payments', hire: false };
  if (path.startsWith('/creators/orders')) return { screen: 'orders', hire: false };
  return { screen: 'work', hire: false };
}

export default function CreatorsLayout({ children }: { children: ReactNode }) {
  const pathname = usePathname() ?? '/creators';
  const { me } = useShop();
  const need = needs(pathname);
  // A shop that already has hires sees them, also after paid work is switched off for it.
  if (!need || (pathname.startsWith('/creators/work?tab=jobs') && me?.hires_open)) return <>{children}</>;
  return (
    <NetworkGate feature={FEATURE[need.screen]} screen={need.screen}>
      {children}
    </NetworkGate>
  );
}
