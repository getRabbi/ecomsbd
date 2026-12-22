/**
 * The `ecomsbd-web` Worker entry (app.ecomsbd.com): the OpenNext worker that
 * `opennextjs-cloudflare build` generates, with one change on the way out:
 * browsers must revalidate prerendered pages and RSC payloads
 * (`lib/browser-cache.ts`). `wrangler.jsonc` points `main` here.
 *
 * The generated worker also exports Durable Object classes; this Worker binds
 * none (Free plan), so they are not re-exported.
 */

import { browserRevalidates } from '../lib/browser-cache.ts';
// @ts-expect-error -- generated at build time by `opennextjs-cloudflare build`, untyped
import openNext from '../.open-next/worker.js';

type Handler = { fetch(request: Request, env: unknown, ctx: unknown): Promise<Response> };

const app = openNext as Handler;

const worker = {
  async fetch(request: Request, env: unknown, ctx: unknown): Promise<Response> {
    return browserRevalidates(await app.fetch(request, env, ctx));
  },
};

export default worker;
