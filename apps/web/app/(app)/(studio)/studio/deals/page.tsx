'use client';

import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense, useEffect } from 'react';

import { PageSkeleton } from '@/components/ui';

/**
 * The deals are the Links tab of My work now. Notices, messages and the phone app still send
 * people here, with `?reviews=` for a deal whose review is open.
 */
export default function StudioDealsPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <ToWork />
    </Suspense>
  );
}

function ToWork() {
  const router = useRouter();
  const reviews = useSearchParams().get('reviews');
  useEffect(() => {
    router.replace(`/studio/work?tab=links${reviews ? `&reviews=${encodeURIComponent(reviews)}` : ''}`);
  }, [router, reviews]);
  return <PageSkeleton />;
}
