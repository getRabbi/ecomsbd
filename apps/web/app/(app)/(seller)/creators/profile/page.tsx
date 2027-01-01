import { Suspense } from 'react';

import { CreatorProfile } from '@/components/seller/creators/CreatorProfile';

/** Seller app final: a creator's page and the offer beside it. */
export default function CreatorProfilePage() {
  return (
    <Suspense fallback={null}>
      <CreatorProfile />
    </Suspense>
  );
}
