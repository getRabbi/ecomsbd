'use client';

import { SellerAnalytics } from '@/components/analytics/SellerAnalytics';
import { FeatureGate } from '@/components/network/Access';

/**
 * A1: Analytics, right under Home in the network nav (never in the Workstation, which
 * keeps `/insights`). Static route: no shell rewrite and no catch-all serves it.
 */
export default function AnalyticsPage() {
  return (
    <FeatureGate feature="deals" title="an.title">
      <SellerAnalytics />
    </FeatureGate>
  );
}
