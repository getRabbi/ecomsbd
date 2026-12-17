/** Next runs this before the app starts: every page change shows the running logo. */
import { documentLinkClicked, navigationStarted } from './lib/logo-loader';

window.addEventListener('click', documentLinkClicked);

export function onRouterTransitionStart(url: string, type: 'push' | 'replace' | 'traverse'): void {
  // Back and forward are already at their address and come from memory.
  if (type !== 'traverse') navigationStarted(url);
}
