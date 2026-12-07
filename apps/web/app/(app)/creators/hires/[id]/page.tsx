'use client';

import { use } from 'react';

import { HireDetail } from '@/components/hire/HireDetail';
import { PageHeader } from '@/components/shell';
import { useSession } from '@/lib/session';

/** V6 WP-H2.5: one hire (the API answers with this side's view). */
export default function HirePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { t } = useSession();
  return (
    <>
      <PageHeader title={t('hire.w.hires')} />
      <HireDetail id={id} />
    </>
  );
}
