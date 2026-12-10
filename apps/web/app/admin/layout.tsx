import type { Metadata } from 'next';
import type { ReactNode } from 'react';

export const metadata: Metadata = {
  title: 'ecomsbd admin',
  robots: { index: false, follow: false },
};

/**
 * Pilot prep: admin pages. No Supabase session here: the admin console is a
 * separate identity (an `X-Admin-Token`), so a seller sign-in is worth nothing.
 */
export default function AdminLayout({ children }: { children: ReactNode }) {
  return <main style={{ maxWidth: 1200, margin: '0 auto', padding: '24px 16px' }}>{children}</main>;
}
