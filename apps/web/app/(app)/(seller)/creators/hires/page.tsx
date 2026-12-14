'use client';

import Link from 'next/link';

import { HireList } from '@/components/hire/HireList';
import { PageHeader } from '@/components/shell';
import { useSession } from '@/lib/session';

/** V6 WP-H2.5: the shop's hires. */
export default function SellerHiresPage() {
  const { t } = useSession();
  return (
    <>
      <PageHeader
        title={t('hire.w.hires')}
        subtitle={t('hire.w.hiresHint')}
        actions={
          <div className="toolbar">
            <Link className="btn" href="/creators/campaigns">
              {t('hire.w.campaigns')}
            </Link>
            <Link className="btn btn--primary" href="/creators/explore" data-testid="hires-find">
              {t('hires.findCreator')}
            </Link>
          </div>
        }
      />
      <div className="content">
        <HireList base="/creators/hires" />
      </div>
    </>
  );
}
