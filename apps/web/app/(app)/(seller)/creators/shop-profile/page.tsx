'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense } from 'react';

import { LEFT, Line } from '@/components/market-v2/icons';
import { ShopProfile } from '@/components/market-v2/ShopProfile';
import { ShopPage } from '@/components/seller/shop/ShopPage';
import { ErrorState, LoadingBlock } from '@/components/ui';
import type { ShopPage as PublicShop } from '@/lib/market-v2';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

export default function ShopProfilePage() {
  return (
    <Suspense fallback={null}>
      <PageOrPreview />
    </Suspense>
  );
}

function PageOrPreview() {
  return useSearchParams().get('preview') ? <Preview /> : <ShopPage />;
}

/** The whole page exactly as a creator sees it, from the same component. */
function Preview() {
  const { t } = useSession();
  const shop = useApi<PublicShop>('/network/my-shop');
  return (
    <div className="content" data-testid="shop-preview">
      <Link href="/creators/shop-profile" className="mv-back mv-back--page">
        <Line d={LEFT} size={19} />
        {t('mv.sp.previewBack')}
      </Link>
      <p className="notice">{t('mv.sp.preview')}</p>
      {shop.error && !shop.data ? <ErrorState error={shop.error} onRetry={shop.reload} /> : null}
      {!shop.data && !shop.error ? <LoadingBlock rows={6} columns={2} /> : null}
      {shop.data ? <ShopProfile shop={shop.data} preview /> : null}
    </div>
  );
}
