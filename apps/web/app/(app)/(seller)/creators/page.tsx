'use client';

import { useRouter } from 'next/navigation';
import { useEffect } from 'react';

/**
 * D9: "Creators" is one screen, Explore. The old page of links redirects there;
 * its marketplace terms moved to a one-time dialog before the first deal goes
 * live (`components/market/JoinTerms.tsx`).
 */
export default function CreatorsRedirect() {
  const router = useRouter();
  useEffect(() => {
    router.replace('/creators/explore');
  }, [router]);
  return null;
}
