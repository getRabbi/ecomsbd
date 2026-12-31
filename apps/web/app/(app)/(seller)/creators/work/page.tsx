'use client';

import { Suspense } from 'react';

import { SellerWork } from '@/components/seller/work/SellerWork';
import { PageSkeleton } from '@/components/ui';

/** Work: jobs, products, requests and finished jobs in one place (Work.dc.html, D1). */
export default function SellerWorkPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <SellerWork />
    </Suspense>
  );
}
