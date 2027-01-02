import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { test } from 'node:test';
import * as integrations from '../lib/integrations.ts';
import { fill } from '../lib/network.ts';
import { workstationBn, workstationEn } from '../lib/workstation-strings.ts';

const src = (file) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');
const real = createRequire(import.meta.url);
const ts = real('typescript');
const { createElement } = real('react');
const { renderToStaticMarkup } = real('react-dom/server');
const words = { en: { ...workstationEn, 'int.comingSoon': 'Coming soon' }, bn: { ...workstationBn, 'int.comingSoon': 'শীঘ্রই আসছে' } };
class ApiError extends Error {
  constructor(code) {
    super(code);
    this.code = code;
  }
}

function ways({ locale = 'en', owner = true, chrome = { data: { extensions: [] } }, ...props } = {}) {
  const asked = [];
  const { outputText } = ts.transpileModule(src('components/seller/desk/OrderWays.tsx'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022, esModuleInterop: true },
  });
  const stubs = {
    '@/components/studio/parts': {
      Panel: ({ title, children }) => createElement('section', null, title, children),
      Pill: ({ tone, children }) => createElement('em', { className: tone }, children),
      useSums: () => ({ num: String, t: (key, params = {}) => fill(words[locale][key] ?? key, params) }),
    },
    'next/link': { __esModule: true, default: ({ href, children }) => createElement('a', { href }, children) },
    '@/lib/api': { ApiError }, '@/lib/integrations': integrations, '@/lib/workstation-register': {},
    '@/lib/shop': { useShop: () => ({ can: () => owner }) },
    '@/lib/useApi': { useApi: (path) => (asked.push(path), path ? { data: null, error: null, ...chrome } : { data: null, error: null }) },
  };
  const out = {};
  new Function('require', 'exports', outputText)((name) => stubs[name] ?? (name.endsWith('.css') ? {} : real(name)), out);
  return { html: renderToStaticMarkup(createElement(out.OrderWays, props)), asked };
}

test('what works now stands first, what is not open yet last and without a link', () => {
  for (const locale of ['en', 'bn']) {
    const { html } = ways({ locale });
    const say = words[locale];
    const order = ['/orders?new=1', '/inbox', '/imports', '/settings/extension'].map((href) => html.indexOf(`href="${href}"`));
    assert.ok(order.every((at, i) => at > 0 && (i === 0 || at > order[i - 1])), locale);
    assert.ok(html.indexOf(say['way.auto']) > order[3] && html.includes(`<b>${say['way.auto']}</b>`));
    assert.ok(html.includes('Shopify') && html.includes('WhatsApp') && html.includes(say['way.website']));
    assert.equal(html.split(say['way.now']).length - 1, 3);
  }
  assert.ok(!ways({ soon: [] }).html.includes(workstationEn['way.auto']));
  assert.ok(!ways({ skip: 'paste' }).html.includes('href="/inbox"'));
});

test('Chrome capture is work by hand, and says where the shop stands with it', () => {
  const none = ways().html;
  assert.ok(none.includes(workstationEn['way.hand']) && none.includes(workstationEn['way.chromeHint']));
  assert.ok(ways({ chrome: { data: { extensions: [{}, {}] } } }).html.includes('2 linked'));
  const closed = ways({ chrome: { error: new ApiError('FEATURE_DISABLED') } }).html;
  assert.ok(closed.includes(workstationEn['way.closed']) && !closed.includes('/settings/extension'));
  // Only the owner may ask; for the others nothing is asked and nothing is claimed.
  const packer = ways({ owner: false });
  assert.deepEqual(packer.asked, [null]);
  assert.ok(packer.html.includes(workstationEn['way.hand']));
});

test('a connection that is not well has a next thing to do, a good one has none', () => {
  for (const health of ['AUTH_EXPIRED', 'DEGRADED', 'WEBHOOK_FAILING', 'SYNC_FAILING', 'NEEDS_ATTENTION', 'SETUP_INCOMPLETE', 'DISABLED']) {
    const key = integrations.nextStep(health);
    assert.ok(workstationEn[key] && workstationBn[key], health);
  }
  for (const health of ['CONNECTED', 'NOT_CONNECTED', 'DISCONNECTED', 'OFFICIAL_SETUP_REQUIRED']) assert.equal(integrations.nextStep(health), null);
  assert.match(src('app/(app)/(workstation)/integrations/page.tsx'), /openProviders\.length \? 'int\.subtitle' : 'int\.subtitleSoon'/);
});

test('stock that is not counted is never a number', () => {
  const list = src('app/(app)/(workstation)/products/page.tsx');
  assert.match(list, /row\.stock_tracking_enabled \? stockTone\(variant/);
  assert.match(list, /tiles\?\.tracked_products \? String\(n\) : t\('pe\.notTracked'\)/);
  assert.match(list, /data\.stock_tracking_enabled \? variant\.stock_on_hand : t\('pe\.notTracked'\)/);
  const form = src('components/OrderComposer.tsx');
  assert.match(form, /variant && line\.counted \? variant\.stock_on_hand : null/);
  assert.match(form, /!found\.stock_tracking_enabled \? null/);
});

test('Analytics and Reports say what they count, and name each other', () => {
  assert.match(src('app/(app)/(workstation)/insights/page.tsx'), /t\('ins\.scope'\)/);
  assert.match(src('components/seller/analytics/SellerAnalytics.tsx'), /t\('s\.an\.scope'\)/);
  assert.ok(workstationEn['ins.scope'].includes('Analytics'));
});

test('the inbox starts with what works', () => {
  const page = src('app/(app)/(workstation)/inbox/page.tsx');
  assert.ok(page.indexOf('<PasteDetect') < page.indexOf('<OrderWays'));
});
