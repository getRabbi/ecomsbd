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
  const { reload, switchShop } = useShop();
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
            onDone={(tenantId) => {
              // Wait for `/me` to report the new shop before Home renders: on the
              // Studio's answer Home would send the user back to the Studio.
              if (tenantId) {
                void switchShop(tenantId, '/home');
                return;
              }
              reload();
              router.replace('/home');
            }}
          />
        </Card>
      </div>
    </>
  );
}
