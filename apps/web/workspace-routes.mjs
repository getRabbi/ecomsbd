import { readdirSync } from 'node:fs';
import { join } from 'node:path';

/**
 * Every top-level workspace route, read from the `(app)` route group so a new
 * screen is covered without editing this file, plus the auth pages whose
 * callbacks have to land on the workspace origin.
 *
 * Shared by `next.config.ts` (the Next worker's apex → app redirects) and
 * `scripts/site-build.mjs` (the static site's `_redirects`), so both hosts send
 * the same paths to `app.ecomsbd.com`.
 */
export function workspaceRoutes(root = process.cwd()) {
  return [
    ...readdirSync(join(root, 'app', '(app)'), { withFileTypes: true })
      .filter((entry) => entry.isDirectory())
      .map((entry) => entry.name),
    'sign-in',
    'reset-password',
    // WP-S4: the public site's role-based sign-up link.
    'signup',
    // Pilot prep: the admin console's pages (an X-Admin-Token, never a seller session).
    'admin',
  ];
}
