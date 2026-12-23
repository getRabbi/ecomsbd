import type { NextConfig } from 'next';

import { shellRewrites } from './shell-routes.mjs';

/**
 * The Cloudflare deployment of this app serves app.ecomsbd.com only
 * (`wrangler.jsonc`). Since step 2.5 (docs/build/PROGRESS_SITE.md) the public
 * site is the static `ecomsbd-site` Worker on ecomsbd.com (its `_redirects`
 * send workspace paths here) and www.ecomsbd.com the `ecomsbd-www` 301 Worker.
 * The host rules below match the app host only, so any other host (a preview
 * or local build) behaves exactly as before.
 */
const SITE_ORIGIN = 'https://ecomsbd.com';
const ON_APP = [{ type: 'host' as const, value: 'app.ecomsbd.com' }];

/**
 * Step 2.5: the public pages exist only on the static site. Their old
 * addresses on the app answer a 301 to the same path (and query) on
 * ecomsbd.com from OpenNext's routing layer, with no server render.
 */
const SITE_PAGES = ['', '/bn'].flatMap((prefix) => [
  `${prefix}/sell`,
  `${prefix}/fees`,
  `${prefix}/how-it-works`,
  `${prefix}/explore`,
  `${prefix}/earn`,
  `${prefix}/deals`,
  `${prefix}/deals/:slug`,
  `${prefix}/shop/:slug`,
  `${prefix}/o/:slug`,
]);

/**
 * WP "Static public site": `SITE_BUILD=static` builds only the public pages
 * (`*.site.tsx` / `*.site.ts` route files, which re-use the same components) as
 * a static export for the `ecomsbd-site` Worker (`wrangler.site.jsonc`,
 * `scripts/site-build.mjs`). Redirects, rewrites and headers do not exist in an
 * export: that build writes `_redirects` and `_headers` instead.
 */
const STATIC_SITE = process.env.SITE_BUILD === 'static';

/** Only our own Worker knows the staff panel's address: a build on another host has no panel. */
const NO_PANEL = process.env.VERCEL ? [{ source: '/admin/:path*', destination: '/_no-such-page' }] : [];

/** R2 F1: old path → where its job lives now (docs/build/ROUTES.md). */
const LEGACY_ROUTES: [string, string][] = [
  // D9: Creators is one screen (Search · Recommended for your deals · Shortlists).
  ['/creators', '/creators/explore'],
  ['/creators/discover', '/creators/explore'],
];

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
      ...SITE_PAGES.map((source) => ({
        source,
        has: ON_APP,
        destination: `${SITE_ORIGIN}${source}`,
        statusCode: 301 as const,
      })),
      // The apex home's internal path (the old apex rewrite's target).
      { source: '/ecomsbd', has: ON_APP, destination: `${SITE_ORIGIN}/`, statusCode: 301 as const },
      { source: '/ecomsbd/bn', has: ON_APP, destination: `${SITE_ORIGIN}/bn`, statusCode: 301 as const },
      // Creator storefronts are served by the static site only (`ecomsbd-site`):
      // the app answers its `/u/{handle}` addresses with a 301 to
      // `ecomsbd.com/@{handle}` from the routing layer, no server render, query
      // kept. The media kit (`/u/{handle}/media-kit`) stays on the app: the
      // static storefront shell sends `/@{handle}/media-kit` here.
      ...['', '/bn'].map((prefix) => ({
        source: `${prefix}/u/:handle`,
        has: ON_APP,
        destination: `${SITE_ORIGIN}${prefix}/@:handle`,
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
      // R2 F1 (R5): old or orphan network paths go where their job lives now, from
      // the routing layer. There are no catch-all pages: any other unknown path is a 404.
      ...LEGACY_ROUTES.map(([source, destination]) => ({ source, destination, permanent: false })),
    ];
  },

  async rewrites() {
    return {
      // `/` sends visitors to the dashboard or sign-in (app/page.tsx).
      beforeFiles: NO_PANEL,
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
      // The staff panel (`lib/panel-route.ts` maps its address here): never cached, indexed
      // or referred from.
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
