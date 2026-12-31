'use client';

import '@/lib/workstation-register';
import type { ReactNode } from 'react';

/** Brings the Workstation's words before anything inside it is drawn. */
export function WorkstationWords({ children }: { children: ReactNode }) {
  return children;
}
