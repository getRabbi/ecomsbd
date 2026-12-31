// Network-first P1 (D1–D5, hard rules 2–4): three shells, nested route groups, nothing before /me.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

import { workspaceRoutes } from '../workspace-routes.mjs';

const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8');

test('nested route groups keep every URL: the apex path set is the one measured on main 6c4062b and /billing, without the staff panel', () => {
  const routes = [...workspaceRoutes(fileURLToPath(new URL('..', import.meta.url)))].sort();
  assert.deepEqual(routes, [
    'analytics', 'automation', 'billing', 'campaigns', 'couriers', 'creators', 'customers', 'dashboard', 'developers',
    'expenses', 'feedback', 'forecasting', 'home', 'imports', 'inbox', 'insights', 'integrations',
    'messaging', 'money', 'network', 'notifications', 'order-sources', 'orders', 'plans', 'pricing',
    'procurement', 'products', 'quick-order', 'reconciliation', 'reset-password', 'returns', 'settings',
    'sign-in', 'signup', 'studio', 'subscription', 'team', 'upgrade', 'workstation',
  ]);
});

test('each route group draws its own app; the shared pages use the app the member came from', () => {
  assert.match(read('../app/(app)/(seller)/layout.tsx'), /<AppLayout app="network">/);
  assert.match(read('../app/(app)/(workstation)/layout.tsx'), /<AppLayout app="workstation">/);
  assert.match(read('../app/(app)/(studio)/layout.tsx'), /<AppLayout app="studio">/);
  assert.match(read('../app/(app)/(shared)/layout.tsx'), /<SharedLayout>/);
  // The (app) layout keeps only the providers: no frame of its own.
  assert.doesNotMatch(read('../app/(app)/layout.tsx'), /<Shell|AppShell/);
});

test('hard rule 3: no nav, shop name or brand from defaults before /me', () => {
  const shells = read('../components/shells/index.tsx');
  // An unknown kind, or a remembered one that does not fit the group, is a skeleton.
  assert.match(shells, /if \(kind !== want\) return <ShellSkeleton \/>;/);
  assert.match(shells, /if \(!kind\) return <ShellSkeleton \/>;/);
  const shell = read('../components/shell.tsx');
  assert.doesNotMatch(shell, /current\?\.name \?\? '—'/);
  assert.match(shell, /data-testid="shop-pending"/);
  const skeleton = shell.slice(shell.indexOf('export function ShellSkeleton'));
  assert.doesNotMatch(skeleton.slice(0, skeleton.indexOf('\n}\n')), /Sidebar|navFor|BrandMark|app\.name/);
});

test('D1/D4: a creator in a seller app goes to the Studio, a seller in the Studio to the Network', () => {
  const shells = read('../components/shells/index.tsx');
  assert.match(shells, /const want: WorkspaceKind = app === 'studio' \? 'CREATOR' : 'SELLER';/);
  assert.match(shells, /if \(wrong && kind\) router\.replace\(homeHref\(kind\)\);/);
  assert.match(read('../app/page.tsx'), /homeHref\(rememberedKind\(\) \?\? 'SELLER'\)/);
  assert.doesNotMatch(read('../app/sign-in/page.tsx'), /: '\/dashboard'\)/);
});

test('D2: the Network has the Workstation button, the Workstation "Back to creators"', () => {
  const shell = read('../components/shell.tsx');
  assert.match(shell, /\{app === 'network' \? <WorkstationLink collapsed=\{collapsed\}/);
  assert.match(shell, /app === 'workstation' \? \(\s*<Link href="\/home" className="navlink navlink--back"/);
  assert.match(shell, /<Link href="\/dashboard" className="navlink navlink--workstation"/);
  // On a phone there is no side menu: the shop's menu has it.
  assert.match(shell, /data-testid="menu-workstation"/);
});
