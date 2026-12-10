import type { ReactNode } from 'react';

import { shellParams } from '@/shell-routes.mjs';

/** Prerendered once as `/studio/deals/_shell`; every slug is rewritten to it (`shell-routes.mjs`). */
export function generateStaticParams() {
  return shellParams('slug');
}

export default function ShellLayout({ children }: { children: ReactNode }) {
  return <>{children}</>;
}
