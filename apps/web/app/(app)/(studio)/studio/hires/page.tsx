'use client';

import { HireList } from '@/components/hire/HireList';
import { FeatureGate } from '@/components/network/Access';
import { PageHeader } from '@/components/shell';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';

/** V6 WP-H2.5: the creator's hires ("My hires", spec §7). */
export default function CreatorHiresPage() {
  const { t } = useSession();
  const { me } = useShop();
  return (
    // Q-3: paid hires open in stages; say so instead of "Your role does not allow this".
    <FeatureGate feature="direct_hire" title="hire.w.myHires" creator open={me?.hires_open}>
      <PageHeader title={t('hire.w.myHires')} subtitle={t('hire.w.myHiresHint')} />
      <div className="content">
        <HireList base="/studio/hires" />
      </div>
    </FeatureGate>
  );
}
