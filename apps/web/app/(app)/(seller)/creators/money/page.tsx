import { Suspense } from 'react';

import { SellerMoney } from '@/components/seller/money/SellerMoney';

/** Payments: what creators are owed and were paid, and the ecomsbd bill. COD stays in the Workstation. */
export default function CreatorsMoneyPage() {
  return (
    <Suspense fallback={null}>
      <SellerMoney />
    </Suspense>
  );
}
