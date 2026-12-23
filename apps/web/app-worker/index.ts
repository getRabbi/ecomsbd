/**
 * The `ecomsbd-web` Worker entry (app.ecomsbd.com): the OpenNext worker that
 * `opennextjs-cloudflare build` generates, with one change on the way in and
 * one on the way out. In: the staff panel answers on its own address only
 * (`lib/panel-route.ts`). Out: browsers must revalidate prerendered pages and
 * RSC payloads (`lib/browser-cache.ts`). `wrangler.jsonc` points `main` here.
 *
 * The generated worker also exports Durable Object classes; this Worker binds
 * none (Free plan), so they are not re-exported.
 */

import { browserRevalidates } from '../lib/browser-cache.ts';
import { keepAddress, panelApi, panelRoute, type PanelEnv } from '../lib/panel-route.ts';
// @ts-expect-error -- generated at build time by `opennextjs-cloudflare build`, untyped
import openNext from '../.open-next/worker.js';

type Handler = { fetch(request: Request, env: unknown, ctx: unknown): Promise<Response> };

const app = openNext as Handler;

const worker = {
  async fetch(request: Request, env: unknown, ctx: unknown): Promise<Response> {
    const panel = panelRoute(request.url, env as PanelEnv);
    if (panel.kind === 'api') return panelApi(request, panel.url);
    if (panel.kind === 'page') {
      return browserRevalidates(keepAddress(await app.fetch(new Request(panel.url, request), env, ctx), panel.address));
    }
    return browserRevalidates(await app.fetch(request, env, ctx));
  },
};

export default worker;
