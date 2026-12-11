import type { NextConfig } from 'next';

import { shellRewrites } from './shell-routes.mjs';
import { workspaceRoutes } from './workspace-routes.mjs';

/**
 * Hostnames of the Cloudflare deployment (see `wrangler.jsonc`). The rules
 * below match these hosts only, so any other host (a preview or local build)
 * behaves exactly as before.
 *
 * The public site lives on the apex and the workspace on `app.`, because the
 * Supabase session is stored per origin: signing in on the apex would leave
 * the seller signed out on `app.`.
 */
const PUBLIC_HOST = 'ecomsbd.com';
const WWW_HOST = 'www.ecomsbd.com';
const APP_HOST = 'app.ecomsbd.com';
const APP_ORIGIN = `https://${APP_HOST}`;

/** Every top-level workspace route (`workspace-routes.mjs`). */
const WORKSPACE_ROUTES = workspaceRoutes();

/**
 * WP "Static public site": `SITE_BUILD=static` builds only the public pages
 * (`*.site.tsx` / `*.site.ts` route files, which re-use the same components) as
 * a static export for the `ecomsbd-site` Worker (`wrangler.site.jsonc`,
 * `scripts/site-build.mjs`). Redirects, rewrites and headers do not exist in an
 * export: that build writes `_redirects` and `_headers` instead.
 */
const STATIC_SITE = process.env.SITE_BUILD === 'static';

/** V5 WP-M1.4: the ecomsbd Network pages and their edge cache policy. */
const NETWORK_CACHE_CONTROL = 'public, s-maxage=60, stale-while-revalidate=300';
const NETWORK_PAGES = ['', '/bn'].flatMap((prefix) => [
  `${prefix}/deals`,
  `${prefix}/deals/:slug`,
  `${prefix}/u/:handle`,
  `${prefix}/shop/:slug`,
  `${prefix}/earn`,
  // WP-S1b/S3: the public site's inner pages render from the site config too.
  `${prefix}/fees`,
  `${prefix}/sell`,
  `${prefix}/how-it-works`,
  `${prefix}/explore`,
]);

/**
 * The web dashboard is a browser client for the existing FastAPI. It has no
 * backend of its own, no database driver and no server-side business logic, so
 * the config here is deliberately small.
 *
 * The headers below are the ones a dashboard that displays money should not be
 * shipped without. They are set here rather than in a proxy so they travel with
 * the app to whatever host it lands on.
 */
const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,

  async redirects() {
    return [
      {
        source: '/:path*',
        has: [{ type: 'host', value: WWW_HOST }],
        destination: `https://${PUBLIC_HOST}/:path*`,
        permanent: true,
      },
      {
        source: `/:route(${WORKSPACE_ROUTES.join('|')})/:rest*`,
        has: [{ type: 'host', value: PUBLIC_HOST }],
        destination: `${APP_ORIGIN}/:route/:rest*`,
        permanent: false,
      },
      // Creator storefronts are served by the static site only (`ecomsbd-site`):
      // the app answers its `/u/{handle}` addresses with a 301 to
      // `ecomsbd.com/@{handle}` from the routing layer, no server render, query
      // kept. The media kit (`/u/{handle}/media-kit`) stays on the app: the
      // static storefront shell sends `/@{handle}/media-kit` here.
      ...['', '/bn'].map((prefix) => ({
        source: `${prefix}/u/:handle`,
        has: [{ type: 'host' as const, value: APP_HOST }],
        destination: `https://${PUBLIC_HOST}${prefix}/@:handle`,
        statusCode: 301 as const,
      })),
      // WP-S4 sign-up link → the sign-in form in sign-up mode. A config redirect
      // runs in OpenNext's routing layer (no server render, STEP 3). The query
      // (`as`, `next`) passes through; /sign-in keeps only a valid role and a
      // safe path (signupRole, safeNextPath).
      {
        source: '/signup',
        destination: '/sign-in?mode=signup',
        permanent: false,
      },
    ];
  },

  async rewrites() {
    return {
      // The apex root is the public product page, `/bn` its Bangla version.
      // Everywhere else `/` keeps sending visitors to the dashboard or sign-in.
      beforeFiles: [
        {
          source: '/',
          has: [{ type: 'host', value: PUBLIC_HOST }],
          destination: '/ecomsbd',
        },
        {
          source: '/bn',
          has: [{ type: 'host', value: PUBLIC_HOST }],
          destination: '/ecomsbd/bn',
        },
        // V6 WP-H1.3: the shareable media kit, before the storefront rule.
        {
          source: '/@:handle/media-kit',
          has: [{ type: 'host', value: PUBLIC_HOST }],
          destination: '/u/:handle/media-kit',
        },
        {
          source: '/bn/@:handle/media-kit',
          has: [{ type: 'host', value: PUBLIC_HOST }],
          destination: '/bn/u/:handle/media-kit',
        },
        // V5 WP-M1.4: creator storefronts live at `/@handle` (and `/bn/@handle`).
        {
          source: '/@:handle',
          has: [{ type: 'host', value: PUBLIC_HOST }],
          destination: '/u/:handle',
        },
        {
          source: '/bn/@:handle',
          has: [{ type: 'host', value: PUBLIC_HOST }],
          destination: '/bn/u/:handle',
        },
      ],
      // STEP 3: workspace detail pages are one prerendered shell each (shell-routes.mjs).
      afterFiles: shellRewrites(),
      fallback: [],
    };
  },

  async headers() {
    return [
      {
        source: '/:path*',
        headers: [
          // This app is never framed. Clickjacking a bulk-action table is a
          // real attack: an invisible frame over "Book selected" ships parcels.
          { key: 'X-Frame-Options', value: 'DENY' },
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
          // No reason for a seller dashboard to reach any of these.
          {
            key: 'Permissions-Policy',
            value: 'camera=(), microphone=(), geolocation=(), payment=()',
          },
        ],
      },
      // V5 WP-M1.4: the public network pages are SSR and the same for every
      // visitor, so the edge caches them briefly (no ISR on this plan).
      ...NETWORK_PAGES.map((source) => ({
        source,
        headers: [{ key: 'Cache-Control', value: NETWORK_CACHE_CONTROL }],
      })),
      // WP-S1: the public home renders from the API's site config, the same for
      // every visitor, so the apex caches it like the network pages.
      ...['/', '/bn'].map((source) => ({
        source,
        has: [{ type: 'host' as const, value: PUBLIC_HOST }],
        headers: [{ key: 'Cache-Control', value: NETWORK_CACHE_CONTROL }],
      })),
      // Pilot prep: admin pages are never cached, indexed or referred from.
      {
        source: '/admin/:path*',
        headers: [
          { key: 'Cache-Control', value: 'no-store' },
          { key: 'X-Robots-Tag', value: 'noindex, nofollow' },
          { key: 'Referrer-Policy', value: 'no-referrer' },
        ],
      },
      {
        source: '/ecomsbd/whatsapp-connect',
        headers: [
          { key: 'Cache-Control', value: 'no-store' },
          { key: 'Referrer-Policy', value: 'no-referrer' },
          { key: 'Cross-Origin-Opener-Policy', value: 'same-origin-allow-popups' },
        ],
      },
    ];
  },
};

const staticSiteConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  output: 'export',
  distDir: process.env.SITE_DIST_DIR ?? '.next-site',
  pageExtensions: ['site.tsx', 'site.ts'],
  trailingSlash: false,
  images: { unoptimized: true },
};

export default STATIC_SITE ? staticSiteConfig : nextConfig;
