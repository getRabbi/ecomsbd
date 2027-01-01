'use client';

import { Suspense } from 'react';

import { WorkPage } from '@/components/studio/WorkPage';
import { PageSkeleton } from '@/components/ui';

/** My work: jobs, applications, offers, links, finished ones and samples as tabs (`?tab=`). */
export default function MyWorkPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <WorkPage />
    </Suspense>
  );
}
