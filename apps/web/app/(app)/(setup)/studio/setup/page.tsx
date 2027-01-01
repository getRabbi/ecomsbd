'use client';

import { useRouter } from 'next/navigation';
import { useEffect } from 'react';

import { CreatorSetup } from '@/components/setup/CreatorSetup';
import { ErrorState, LoadingNote } from '@/components/ui';
import type { CreatorProfileView } from '@/lib/market';
import { workspaceKind } from '@/lib/me';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

/**
 * The creator's first steps on a page of their own, without the Studio's menu around them (D26).
 * It opens at the first thing still missing; with nothing missing, or from a shop, the Studio.
 */
export default function StudioSetupPage() {
  const router = useRouter();
  const { me, current } = useShop();
  const creator = workspaceKind(current ?? undefined) === 'CREATOR';
  const profile = useApi<CreatorProfileView>(creator ? '/market/creator/profile' : null);
  const leave = me ? !creator || profile.data?.next_step === 'DONE' : false;

  useEffect(() => {
    if (leave) router.replace('/studio');
  }, [leave, router]);

  if (profile.error) {
    return (
      <div className="authpage">
        <ErrorState error={profile.error} onRetry={profile.reload} />
      </div>
    );
  }
  if (!profile.data || leave) {
    return (
      <div className="authpage">
        <LoadingNote screen />
      </div>
    );
  }
  return <CreatorSetup profile={profile.data} />;
}
