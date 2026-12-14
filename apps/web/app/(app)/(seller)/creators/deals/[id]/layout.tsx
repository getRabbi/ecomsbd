import type { ReactNode } from 'react';

import { shellParams } from '@/shell-routes.mjs';

/** Prerendered once as `/creators/deals/_shell`; every id is rewritten to it (`shell-routes.mjs`). `/creators/deals/new` is static and wins. */
export function generateStaticParams() {
  return shellParams('id');
}

export default function ShellLayout({ children }: { children: ReactNode }) {
  return <>{children}</>;
}
