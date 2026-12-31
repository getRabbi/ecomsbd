'use client';

import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense, useEffect } from 'react';

import { PageSkeleton } from '@/components/ui';

/**
 * Disputes are a tab of Earnings now. Messages, notifications and the phone app still send
 * people here, with `?commission=` for a dispute about one commission.
 */
export default function StudioDisputesPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <ToClaims />
    </Suspense>
  );
}

function ToClaims() {
  const router = useRouter();
  const commission = useSearchParams().get('commission');
  useEffect(() => {
    router.replace(`/studio/earnings?tab=claims${commission ? `&commission=${encodeURIComponent(commission)}` : ''}`);
  }, [router, commission]);
  return <PageSkeleton />;
}
