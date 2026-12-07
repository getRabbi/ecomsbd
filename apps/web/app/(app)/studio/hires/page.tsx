'use client';

import { HireList } from '@/components/hire/HireList';
import { PageHeader } from '@/components/shell';
import { useSession } from '@/lib/session';

/** V6 WP-H2.5: the creator's hires ("My hires", spec §7). */
export default function CreatorHiresPage() {
  const { t } = useSession();
  return (
    <>
      <PageHeader title={t('hire.w.myHires')} subtitle={t('hire.w.myHiresHint')} />
      <div className="content">
        <HireList base="/studio/hires" />
      </div>
    </>
  );
}
