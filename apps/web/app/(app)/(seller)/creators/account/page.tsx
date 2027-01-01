'use client';

import { Suspense } from 'react';

import { SellerSettings } from '@/components/seller/settings/SellerSettings';

/** D22: the one Settings page of the seller's app and the Workstation. */
export default function NetworkSettingsPage() {
  return (
    <Suspense fallback={null}>
      <SellerSettings />
    </Suspense>
  );
}
