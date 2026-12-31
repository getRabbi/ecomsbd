import { Suspense } from 'react';

import { SellerOrders } from '@/components/seller/orders/SellerOrders';

/** Orders (D20): only the ones that a creator brought; the rest is the Workstation's. */
export default function CreatorOrdersPage() {
  return (
    <Suspense fallback={null}>
      <SellerOrders />
    </Suspense>
  );
}
