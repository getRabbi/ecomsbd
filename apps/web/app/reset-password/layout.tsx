import type { ReactNode } from 'react';

import { SessionProvider } from '@/lib/session';

/** WP-S1: the session provider moved here from the root layout. */
export default function Layout({ children }: { children: ReactNode }) {
  return <SessionProvider>{children}</SessionProvider>;
}
