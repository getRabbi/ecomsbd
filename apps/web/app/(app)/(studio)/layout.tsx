import type { Metadata } from 'next';
import type { ReactNode } from 'react';

import { AppLayout } from '@/components/shells';

/**
 * Network-first: the studio app's frame (D2, D4, D5). S1: a server layout so the tab
 * title names the app before any JS runs; the shell then adds the page and the language.
 */
export const metadata: Metadata = {
  title: { default: 'ecomsbd Creator', template: '%s · ecomsbd Creator' },
};

export default function Layout({ children }: { children: ReactNode }) {
  return <AppLayout app="studio">{children}</AppLayout>;
}
