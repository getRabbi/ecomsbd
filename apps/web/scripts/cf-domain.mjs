#!/usr/bin/env node
/**
 * Point ONE Workers custom domain at a Worker and leave every other domain as
 * it is. `wrangler deploy` and `wrangler triggers deploy` cannot do that: they
 * replace the Worker's whole domain list with the routes in its config. Used
 * for the www rollback (docs/build/PROGRESS_SITE.md, "www Worker").
 *
 *   node scripts/cf-domain.mjs <hostname> <worker>           dry run: where it points, what would change
 *   node scripts/cf-domain.mjs <hostname> <worker> --apply   move it
 *
 * Auth: the wrangler login (`wrangler auth token`). The token is never printed.
 */
import { execFileSync } from 'node:child_process';

const API = 'https://api.cloudflare.com/client/v4';
const [hostname, worker, flag] = process.argv.slice(2);
if (!hostname || !worker || (flag !== undefined && flag !== '--apply')) {
  console.error('usage: node scripts/cf-domain.mjs <hostname> <worker> [--apply]');
  process.exit(2);
}

function loginToken() {
  const out = execFileSync('npx', ['wrangler', 'auth', 'token', '--json'], {
    encoding: 'utf8',
    shell: process.platform === 'win32',
    // An API token in the environment would win over the login; this script uses the login.
    env: { ...process.env, CLOUDFLARE_API_TOKEN: '' },
    stdio: ['ignore', 'pipe', 'ignore'],
  });
  return JSON.parse(out).token;
}

const token = loginToken();

async function cf(method, path, body) {
  const response = await fetch(API + path, {
    method,
    headers: { authorization: `Bearer ${token}`, 'content-type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const json = await response.json().catch(() => ({}));
  if (!response.ok || json.success === false) {
    const where = path.replace(/accounts\/[^/]+/, 'accounts/…');
    throw new Error(`${method} ${where}: HTTP ${response.status} ${JSON.stringify(json.errors ?? '').slice(0, 300)}`);
  }
  return json.result;
}

const accounts = await cf('GET', '/accounts');
if (accounts.length !== 1) throw new Error(`the login sees ${accounts.length} accounts`);
const account = accounts[0].id;

async function owners() {
  const zone = hostname.split('.').slice(-2).join('.');
  const all = await cf('GET', `/accounts/${account}/workers/domains`);
  return all
    .filter((d) => d.hostname === zone || d.hostname.endsWith(`.${zone}`))
    .map((d) => `${d.hostname} → ${d.service}`)
    .sort();
}

const before = await owners();
console.log(`before:\n  ${before.join('\n  ')}`);
if (before.includes(`${hostname} → ${worker}`)) {
  console.log(`${hostname} already points at ${worker}: nothing to do`);
  process.exit(0);
}

const script = `/accounts/${account}/workers/scripts/${encodeURIComponent(worker)}`;
// Without `replace_state` the changeset lists only what this one origin changes.
const change = await cf('POST', `${script}/domains/changeset`, [{ hostname }]);
const names = (list) => (list ?? []).map((d) => d.hostname).join(', ') || '-';
console.log(
  `changeset for ${worker}: added ${names(change.added)} | updated ${names(change.updated)} | ` +
    `removed ${names(change.removed)} | conflicting ${names(change.conflicting)}`,
);
if ((change.removed ?? []).length) throw new Error('the change would remove domains: refusing');
if (flag !== '--apply') {
  console.log('dry run: add --apply to move it');
  process.exit(0);
}

await cf('PUT', `${script}/domains/records`, {
  override_scope: false,
  override_existing_origin: true,
  override_existing_dns_record: false,
  origins: [{ hostname }],
});
console.log(`after:\n  ${(await owners()).join('\n  ')}`);
