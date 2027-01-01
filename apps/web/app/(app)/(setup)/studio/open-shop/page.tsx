'use client';

import { ShopSetupPage } from '@/components/setup/ShopSetupPage';
import { useShop } from '@/lib/shop';

/**
 * WP "Two personas" (B1): "Open a shop" from a creator's avatar menu. The same two questions as
 * after sign-up; the new shop becomes the active workspace, the Studio stays one switch away.
 * `switchShop` waits for `/me` to report the new shop: on the Studio's answer, Home would send
 * the person back to the Studio.
 */
export default function OpenShopPage() {
  const { switchShop } = useShop();
  return <ShopSetupPage shop={null} fromStudio onDone={(tenantId) => (tenantId ? void switchShop(tenantId, '/home') : undefined)} />;
}
