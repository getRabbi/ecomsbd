'use client';

import type { ReactNode } from 'react';

import { SharedLayout } from '@/components/shells';

/** Network-first: team, notifications, feedback and plans sit in the app the member came from. */
export default function Layout({ children }: { children: ReactNode }) {
  return <SharedLayout>{children}</SharedLayout>;
}
