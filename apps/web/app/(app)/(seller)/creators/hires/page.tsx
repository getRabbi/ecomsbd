'use client';

import { HireList } from '@/components/hire/HireList';
import { PageHeader } from '@/components/shell';
import { useSession } from '@/lib/session';

/** V6 WP-H2.5: the shop's hires. */
export default function SellerHiresPage() {
  const { t } = useSession();
  return (
    <>
      <PageHeader title={t('hire.w.hires')} subtitle={t('hire.w.hiresHint')} />
      <div className="content">
        <HireList base="/creators/hires" />
      </div>
    </>
  );
}
