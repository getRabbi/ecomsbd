import type { ReactNode } from 'react';

import { shellParams } from '@/shell-routes.mjs';

/** Prerendered once as `/studio/opportunities/_shell`; every id is rewritten to it (`shell-routes.mjs`). */
export function generateStaticParams() {
  return shellParams('id');
}

export default function ShellLayout({ children }: { children: ReactNode }) {
  return <>{children}</>;
}
