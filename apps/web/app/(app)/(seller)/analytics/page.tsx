import { Suspense } from 'react';

import { NetworkGate } from '@/components/network/Access';
import { SellerAnalytics } from '@/components/seller/analytics/SellerAnalytics';

/**
 * A1: Analytics, right under Home in the network nav (never in the Workstation, which
 * keeps `/insights`). Static route: no shell rewrite and no catch-all serves it.
 * E2: its API answers only an open shop, so an unverified one sees where it stands, as on Work.
 */
export default function AnalyticsPage() {
  return (
    <NetworkGate feature="deals" screen="analytics">
      <Suspense fallback={null}>
        <SellerAnalytics />
      </Suspense>
    </NetworkGate>
  );
}
