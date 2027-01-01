import { askLastAnswers, startBootstrap } from './api';
import { bootApp, firstReads, homeReads } from './get-hub';
import { rememberedKind } from './me';

/** sessionStorage key of the app a shared page sits in (`APP_KEY` in components/shell). */
const SHARED_APP_KEY = 'ecomsbd.app';

/**
 * Ask for what the page at `pathname` needs first. The workspace does it in its first render,
 * before any child asks for `/me` or the badge; the login page does it the moment somebody is
 * in, while the page itself still loads. The second start finds the first and does nothing.
 */
export function startWorkspace(userId: string, pathname: string, search: string): void {
  let stored: string | null = null;
  try {
    stored = window.sessionStorage.getItem(SHARED_APP_KEY);
  } catch {}
  const kind = rememberedKind();
  // A creator has one such page, the Studio's Home, and a shop may not read it. On a device
  // that has seen neither, the page itself tells.
  const studio = /^\/studio\/?$/.test(pathname);
  const mine = kind === null || studio === (kind === 'CREATOR');
  if (!startBootstrap(bootApp(pathname, kind, stored), userId, mine ? firstReads(pathname, search) : [])) return;
  const home = mine ? homeReads(pathname) : [];
  if (home.length) askLastAnswers(home);
}
