import type { Metadata, Viewport } from 'next';
import type { ReactNode } from 'react';

import './globals.css';

export const metadata: Metadata = {
  // U5: each app shell sets its own tab title (Network, Creator Studio, Workstation).
  title: 'ecomsbd',
  description: 'ecomsbd: the creator network, Creator Studio and the seller Workstation.',
  // A seller dashboard has nothing to gain from being indexed, and its URLs
  // are not public content.
  robots: { index: false, follow: false },
};

export const viewport: Viewport = {
  width: 'device-width',
  initialScale: 1,
  // S2: draw under the notch and home bar; bars pad themselves with env(safe-area-inset-*).
  viewportFit: 'cover',
};

/**
 * WP-S1: the Supabase session lives only where it is used (the workspace, sign-in,
 * reset-password and the index redirect), so the public site ships no auth code.
 */
export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        {children}
      </body>
    </html>
  );
}
