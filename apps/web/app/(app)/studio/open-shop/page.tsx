'use client';

import { useRouter } from 'next/navigation';

import { PageHeader } from '@/components/shell';
import { ShopForm } from '@/components/ShopSetup';
import { Card } from '@/components/ui';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';

/**
 * WP "Two personas" (B1): "Open a shop" from a creator's avatar menu. The same
 * short shop form as sign-up; the new shop becomes the active workspace, and
 * the Studio stays one switch away.
 */
export default function OpenShopPage() {
  const { t } = useSession();
  const { reload } = useShop();
  const router = useRouter();
  return (
    <>
      <PageHeader title={t('net.openShop.title')} subtitle={t('net.openShop.subtitle')} />
      <div className="content">
        <Card>
          <ShopForm
            mode="create"
            shop={null}
            trimmed
            onDone={() => {
              reload();
              router.replace('/home');
            }}
          />
        </Card>
      </div>
    </>
  );
}
