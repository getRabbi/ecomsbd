'use client';

import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense, useEffect } from 'react';

import { PageSkeleton } from '@/components/ui';

/** The paid jobs are the first tab of My work now; one job is still `/studio/hires/{id}`. */
export default function CreatorHiresPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <ToWork />
    </Suspense>
  );
}

function ToWork() {
  const router = useRouter();
  const tab = useSearchParams().get('tab');
  useEffect(() => {
    router.replace(`/studio/work?tab=${tab === 'offers' ? 'offers' : 'hires'}`);
  }, [router, tab]);
  return <PageSkeleton />;
}
