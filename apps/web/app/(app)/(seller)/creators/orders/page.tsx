'use client';

import '@/lib/seller-register';
import dynamic from 'next/dynamic';
import Link from 'next/link';
import { Suspense } from 'react';

import { PageHeader } from '@/components/shell';
import { PageSkeleton } from '@/components/ui';
import { useSession } from '@/lib/session';

/** The list and its courier booking are their own chunk: the frame is there first. */
const CreatorOrders = dynamic(() => import('@/components/network/CreatorOrders').then((m) => m.CreatorOrders), {
  ssr: false,
  loading: () => <PageSkeleton />,
});

/** Orders (Orders.dc.html, D20): only the ones that a creator brought; the rest is the Workstation's. */
export default function CreatorOrdersPage() {
  const { t } = useSession();
  return (
    <>
      <PageHeader
        title={t('s.ord.title')}
        subtitle={t('s.ord.sub')}
        actions={
          <Link className="btn" href="/creators/orders?add=1" data-testid="orders-add">
            {t('s.ord.add')}
          </Link>
        }
      />
      <div className="content">
        <Suspense fallback={<PageSkeleton />}>
          <CreatorOrders />
        </Suspense>
      </div>
    </>
  );
}
