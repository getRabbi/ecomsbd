import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { QUICK_ACTIONS, navFor } from '../lib/nav.ts';
import { NETWORK_ACTIONS, PALETTE_SEARCH, STUDIO_ACTIONS, matchesTerm, paletteActions, paletteBn, paletteEn, palettePages } from '../lib/palette.ts';

/** Round 2 F3 (R4): search and notifications belong to the app you are in. */

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');
const hrefs = (groups) => groups.flatMap((group) => group.items.map((item) => item.href));

test('Network palette: its own actions and one "Open Workstation", nothing else from the Workstation', () => {
  assert.deepEqual(
    NETWORK_ACTIONS.map((action) => action.id),
    ['post-deal', 'invite', 'find', 'new-creators', 'analytics', 'add-order', 'payments', 'shop-profile', 'settings', 'workstation'],
  );
  const workstation = new Set([...hrefs(navFor('workstation')), ...QUICK_ACTIONS.map((action) => action.href)]);
  // A1: Analytics is a network page (the `(seller)` group), not the Workstation.
  const leaving = NETWORK_ACTIONS.filter((action) => !action.href.startsWith('/creators/') && action.href !== '/analytics');
  assert.deepEqual(leaving.map((action) => action.id), ['workstation']);
  assert.equal(leaving[0].labelKey, 'pal.openWorkstation');
  for (const href of hrefs(palettePages('network'))) assert.ok(!workstation.has(href) || href === '/home', href);
  assert.deepEqual(PALETTE_SEARCH.network, ['creators', 'deals', 'creatorOrders']);
});

test('Studio palette: Find deals, Copy my link, Share kit, Earnings, Rate card, Settings; searches deals and brands', () => {
  assert.deepEqual(
    STUDIO_ACTIONS.map((action) => action.labelKey),
    ['pal.st.findDeals', 'pal.st.copyLink', 'pal.st.shareKit', 'nav.earnings', 'pal.st.rateCard', 'nav.settings'],
  );
  for (const action of STUDIO_ACTIONS) assert.ok(action.href.startsWith('/studio'), action.href);
  assert.equal(STUDIO_ACTIONS.find((action) => action.id === 'copy-link')?.run, 'copy-link');
  for (const href of hrefs(palettePages('studio'))) assert.ok(href.startsWith('/studio'), href);
  assert.deepEqual(PALETTE_SEARCH.studio, ['studioDeals', 'brands']);
});

test('Workstation palette keeps today\'s actions and its own pages', () => {
  assert.equal(paletteActions('workstation'), QUICK_ACTIONS);
  assert.deepEqual(PALETTE_SEARCH.workstation, ['orders', 'customers', 'products']);
  const pages = hrefs(palettePages('workstation'));
  assert.ok(pages.includes('/dashboard') && !pages.some((href) => href.startsWith('/creators') || href.startsWith('/studio')));
});

test('every palette and bell string exists in English and Bangla; matching is case-insensitive in both', () => {
  assert.deepEqual(Object.keys(paletteBn).sort(), Object.keys(paletteEn).sort());
  for (const value of Object.values(paletteBn)) assert.ok(value.trim().length > 0);
  assert.ok(matchesTerm('abaya', 'Cotton ABAYA', null));
  assert.ok(matchesTerm('শাড়ি', null, 'সুতি শাড়ি'));
  assert.ok(!matchesTerm('watch', 'Cotton Abaya'));
});

test('the palette is drawn per app and asks only its app\'s sources', async () => {
  const palette = await read('../components/CommandPalette.tsx');
  assert.match(palette, /export function CommandPalette\(\{ app, onClose \}/);
  assert.match(palette, /PALETTE_SEARCH\[app\]/);
  assert.doesNotMatch(palette, /navFor\('network'\), \.\.\.navFor\('workstation'\)/);
  assert.match(palette, /'\/discovery\/search'/);
  assert.match(palette, /via_creator: true/);
  const shell = await read('../components/shell.tsx');
  assert.match(shell, /<CommandPalette app=\{app\} onClose=\{closePalette\} \/>/);
});

test('the bell is a popover: latest 10 of this app, mark one or all, "See all" in the same frame, live count', async () => {
  const shell = await read('../components/shell.tsx');
  assert.match(shell, /data-testid="bell-popover"/);
  assert.match(shell, /useApi<Page<AppNotification>>\(open \? '\/notifications' : null, \{ app, limit: 10, lang: locale \}\)/);
  assert.match(shell, /api\.post\('\/notifications\/read-all', undefined, \{ app \}\)/);
  assert.match(shell, /api\.post\(`\/notifications\/\$\{notification\.id\}\/read`/);
  assert.match(shell, /<Link href="\/notifications"[^>]*data-testid="bell-see-all"/);
  assert.match(shell, /hrefFor\(notification, app\)/);
  assert.match(shell, /useUnreadCount\(pathname, app\)/);

  const lib = await read('../lib/notifications.ts');
  const poll = Number(/BELL_POLL_MS = ([\d_]+)/.exec(lib)?.[1].replace(/_/g, ''));
  assert.ok(poll >= 60_000, 'the fallback poll is no faster than every 60 s');
  assert.match(lib, /request\.topics \? request\.topics\.has\('notifications'\) : request\.fresh/);
  assert.match(lib, /'\/notifications\/unread-count', \{ app \}/);
  // A network notice opens inside the network, never the Workstation's order page.
  assert.match(lib, /network: \{ network_access: '\/home', hire: '\/creators\/hires', order: '\/creators\/deals\?tab=orders'/);

  const page = await read('../app/(app)/(shared)/notifications/page.tsx');
  assert.match(page, /const app = useShellApp\(\);/);
  assert.match(page, /const query = \{ app, /);
});

test('the notifications API filters by app (list, unread count, read all)', async () => {
  const api = await read('../../../backend/app/api/v1/analytics.py');
  assert.match(api, /NotificationApp = Annotated\[Literal\["network", "studio", "workstation"\] \| None, Query\(\)\]/);
  assert.equal((api.match(/app: NotificationApp = None/g) ?? []).length, 3);
});
