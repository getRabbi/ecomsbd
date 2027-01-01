'use client';

import { useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { Suspense } from 'react';

import { OverlayStudio } from '@/components/hire/OverlayStudio';
import { PageHeader } from '@/components/shell';
import { Card, EmptyState } from '@/components/ui';
import { useSession } from '@/lib/session';

/** V6 WP-H3.2: Overlay Studio for a hire (`?hire=`) or a creator's deal (`?contract=`). */
export default function OverlayStudioPage() {
  return (
    <Suspense fallback={null}>
      <Studio />
    </Suspense>
  );
}

function Studio() {
  const { t } = useSession();
  const query = useSearchParams();
  const hire = query.get('hire') ?? undefined;
  const contract = query.get('contract') ?? undefined;
  return (
    <>
      <PageHeader title={t('ov.title')} />
      {hire || contract ? (
        <OverlayStudio hireId={hire} contractId={hire ? undefined : contract} format={query.get('format') ?? undefined} />
      ) : (
        // S6: opened without a hire or deal, say where overlays come from instead of a blank page.
        <div className="content">
          <Card>
            <EmptyState
              title={t('ov.none')}
              hint={t('ov.noneHint')}
              action={
                <Link className="btn" href="/creators/work?tab=jobs">
                  {t('ov.goHires')}
                </Link>
              }
            />
          </Card>
        </div>
      )}
    </>
  );
}
