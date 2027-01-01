'use client';

import { useRouter } from 'next/navigation';
import { useEffect } from 'react';

import { LogoLoader } from '@/components/Loader';
import { homeHref } from '@/lib/nav';
import { SessionProvider, useSession } from '@/lib/session';
import { rememberedKind } from '@/lib/me';

/**
 * The entry point decides where a visitor belongs, and nothing else.
 *
 * It waits for Supabase to restore the session first: redirecting before that
 * settles would bounce a signed-in seller to the sign-in page on every cold
 * load, which looks exactly like being signed out.
 */
export default function IndexPage() {
  return (
    <SessionProvider>
      <IndexRedirect />
    </SessionProvider>
  );
}

function IndexRedirect() {
  const router = useRouter();
  const { session, loading, locale } = useSession();

  useEffect(() => {
    if (loading) {
      return;
    }
    // D1: a seller lands on the Network, a creator on the Studio (the kind this
    // browser last confirmed; the route group corrects it once `/me` answers).
    router.replace(session ? homeHref(rememberedKind() ?? 'SELLER') : '/sign-in');
  }, [loading, session, router]);

  return (
    <div className="authpage">
      <LogoLoader label={locale === 'bn' ? 'লোড হচ্ছে' : 'Loading'} screen />
    </div>
  );
}
