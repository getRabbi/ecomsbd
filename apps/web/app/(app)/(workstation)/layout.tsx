'use client';

import type { ReactNode } from 'react';

import { AppLayout } from '@/components/shells';

/** Network-first: the workstation app's frame (D2, D4, D5). */
export default function Layout({ children }: { children: ReactNode }) {
  return <AppLayout app="workstation">{children}</AppLayout>;
}
