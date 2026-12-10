import { usePathname } from 'next/navigation';
import { useSyncExternalStore } from 'react';

import { SHELL, shellSegment } from '@/shell-routes.mjs';

const subscribe = () => () => {};

/**
 * The route param of a workspace detail page served from its prerendered shell
 * (`shell-routes.mjs`). Next passes `_shell` for every id, so the real one comes
 * from the address bar. Null until hydration (the shell was prerendered with
 * `_shell` in its path); the (app) layout shows "Loading…" until then anyway.
 */
export function useShellParam(value: string, prefix: string): string | null {
  const pathname = usePathname();
  const hydrated = useSyncExternalStore(
    subscribe,
    () => true,
    () => false,
  );
  if (value !== SHELL) return value;
  return hydrated ? shellSegment(pathname, prefix) : null;
}
