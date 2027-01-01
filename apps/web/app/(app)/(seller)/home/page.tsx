'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import { useRouter } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';

import { SellerHome } from '@/components/seller/home/SellerHome';
import { ErrorState, PageSkeleton } from '@/components/ui';
import { api } from '@/lib/api';
import { workspaceKind } from '@/lib/me';
import { accessFeature } from '@/lib/seller-home';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';

/**
 * The seller's Home (seller final, S3). A creator's workspace goes to the Studio. The site's
 * "Request access" link lands here with `?access=<feature>`: it is noted once, then the
 * address is clean again.
 */
export default function SellerHomePage() {
  const { t } = useSession();
  const { current, permissions } = useShop();
  const router = useRouter();
  const creator = workspaceKind(current ?? undefined) === 'CREATOR';
  useEffect(() => {
    if (creator) router.replace('/studio');
  }, [creator, router]);

  const known = permissions !== null && !creator;
  const [noted, setNoted] = useState(false);
  const [requestError, setRequestError] = useState<unknown>(null);
  const handled = useRef(false);
  useEffect(() => {
    if (!known || handled.current) return;
    handled.current = true;
    const feature = accessFeature(window.location.search);
    if (!feature) return;
    void api
      .post('/early-access', { feature })
      .then(() => setNoted(true))
      .catch(setRequestError)
      .finally(() => router.replace('/home'));
  }, [known, router]);

  if (creator) return null;
  // P4: a skeleton, not an empty page, until /me answers.
  if (!known) return <PageSkeleton />;
  return (
    <>
      {noted ? (
        <div className="notice notice--good" role="status">
          {t('home.accessNoted')}
        </div>
      ) : null}
      {requestError ? <ErrorState error={requestError} /> : null}
      <SellerHome />
    </>
  );
}
