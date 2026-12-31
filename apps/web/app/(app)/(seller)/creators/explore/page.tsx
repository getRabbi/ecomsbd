import { Suspense } from 'react';

import { FeatureGate } from '@/components/network/Access';
import { FindCreators } from '@/components/seller/creators/FindCreators';

/** Seller app final: Find creators. D7: its API is called only once `/me` says browsing is open. */
export default function ExplorePage() {
  return (
    <FeatureGate feature="explore" title="nav.creators">
      <Suspense fallback={null}>
        <FindCreators />
      </Suspense>
    </FeatureGate>
  );
}
