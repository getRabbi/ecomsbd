import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

import { build } from 'esbuild';

/**
 * Draws real components in a test: bundles them for Node (class names stay readable, `next/link`
 * is a plain link) and hands back what `entry` exports. No browser, no Next server.
 */
const WEB = fileURLToPath(new URL('../../', import.meta.url));

const stubs = {
  name: 'site-stubs',
  setup(b) {
    b.onResolve({ filter: /^next\/(link|server|navigation)$/ }, (args) => ({ path: args.path, namespace: 'stub' }));
    b.onLoad({ filter: /.*/, namespace: 'stub' }, (args) => ({
      resolveDir: WEB,
      loader: 'jsx',
      contents: {
        'next/link': "import { createElement } from 'react'; export default function Link({ prefetch, ...rest }) { return createElement('a', rest); }",
        'next/server': 'export const connection = async () => undefined;',
        'next/navigation':
          "export const useRouter = () => ({ push() {}, replace() {}, prefetch() {} }); export const usePathname = () => '/'; export const useSearchParams = () => new URLSearchParams();",
      }[args.path],
    }));
    b.onLoad({ filter: /\.module\.css$/ }, () => ({ loader: 'js', contents: 'export default new Proxy({}, { get: (_t, key) => String(key) });' }));
    b.onLoad({ filter: /\.css$/ }, () => ({ loader: 'empty', contents: '' }));
  },
};

export async function bundle(entry) {
  const dir = mkdtempSync(join(tmpdir(), 'site-render-'));
  const out = join(dir, 'entry.mjs');
  const require = "import { createRequire as __cr } from 'node:module'; const require = __cr(import.meta.url);";
  try {
    const result = await build({
      stdin: { contents: entry, resolveDir: WEB, loader: 'tsx' },
      bundle: true,
      write: false,
      platform: 'node',
      format: 'esm',
      jsx: 'automatic',
      tsconfig: join(WEB, 'tsconfig.json'),
      define: {
        'process.env.NODE_ENV': '"production"',
        'process.env.NEXT_PUBLIC_API_BASE_URL': '"https://api.test/v1"',
        'process.env.NEXT_PUBLIC_SUPABASE_URL': '"https://auth.test"',
        'process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY': '"test"',
        'process.env.SITE_BUILD': '"static"',
      },
      banner: { js: require },
      plugins: [stubs],
      logLevel: 'error',
    });
    writeFileSync(out, result.outputFiles[0].contents);
    return await import(pathToFileURL(out).href);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

/** What a reader of the page sees: the text, and the words read aloud or given to search. */
export function textOf(html) {
  const spoken = [...html.matchAll(/ (?:aria-label|aria-valuetext|alt|title)="([^"]*)"/g)].map((m) => m[1]);
  const data = [...html.matchAll(/<script type="application\/ld\+json">(.*?)<\/script>/gs)].map((m) => m[1]);
  const body = html
    .replace(/<script\b.*?<\/script>/gs, ' ')
    .replace(/<style\b.*?<\/style>/gs, ' ')
    .replace(/<!--.*?-->/gs, '')
    .replace(/<[^>]+>/g, '\n');
  return [body, ...spoken, ...data]
    .join('\n')
    .replace(/&#x27;/g, "'")
    .replace(/&quot;/g, '"')
    .replace(/&amp;/g, '&')
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean);
}
