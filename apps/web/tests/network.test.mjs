import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import test from 'node:test';

import {
  copy,
  dealsQuery,
  localPath,
  money,
  perDelivered,
  plainTerms,
  productJsonLd,
  simulate,
  takeHref,
  title,
} from '../lib/network.ts';
import { breakEvenAt, creatorEarns, profitAt } from '../lib/market.ts';
import { landingForm, visitorAddress } from '../lib/visitor.ts';

/**
 * V5 WP-M1.4 / M1.5: the public network's helpers and the deal wizard's math.
 * The pages only show projection fields; these check what they say.
 */

const deal = {
  slug: 'cotton-panjabi-a1b2c3',
  title_en: 'Cotton Panjabi',
  title_bn: 'কটন পাঞ্জাবি',
  category: 'mens-fashion',
  tags: [],
  display_price_paisa: 100_000,
  per_delivered_paisa: 12_000,
  commission: { basis: 'PERCENT', rate_bps: 1200, attribution_window_days: 7, customer_discount_bps: 500, samples_allowed: true, min_level: 2 },
  image_urls: [],
  seller_name: 'Noor Fashion',
  seller_slug: null,
  badges: [],
  creators_earning_band: null,
  deal_mode: 'OPEN',
  published_at: null,
  description_en: 'Soft cotton',
  description_bn: null,
  similar: [],
};

test('money and per-delivered read in both languages', () => {
  assert.equal(money(120_000, 'en'), '৳1,200');
  assert.equal(money(120_050, 'en'), '৳1,200.50');
  assert.equal(money(120_000, 'bn'), '৳১,২০০');
  assert.equal(perDelivered(deal, 'en'), '৳120 / delivered order');
  assert.equal(title(deal, 'bn'), 'কটন পাঞ্জাবি');
  assert.equal(title({ ...deal, title_bn: null }, 'bn'), 'Cotton Panjabi');
});

test('terms in plain words say only delivered orders pay', () => {
  const en = plainTerms(deal.commission, 'en');
  assert.ok(en.includes('You earn 12% of the product price.'));
  assert.ok(en.includes(copy.en.termDelivered));
  assert.ok(en.some((line) => line.includes('7 days')));
  assert.ok(en.some((line) => line.includes('5%')));
  assert.ok(en.includes(copy.en.termSamples));
  assert.ok(plainTerms(deal.commission, 'bn').some((line) => line.includes('১২%')));
});

test('simulator, links and query strings', () => {
  assert.deepEqual(simulate(12_000, [5, 10]), [
    { delivered: 5, earn: 60_000 },
    { delivered: 10, earn: 120_000 },
  ]);
  assert.equal(localPath('/deals', 'bn'), '/bn/deals');
  assert.equal(localPath('/deals', 'en'), '/deals');
  assert.equal(takeHref('a b', 'bn'), 'https://app.ecomsbd.com/studio/deals/a%20b?take=1&lang=bn');
  assert.equal(dealsQuery({ q: 'panjabi', category: undefined, sort: '' }), '?q=panjabi');
  assert.equal(dealsQuery({}), '');
});

test('structured data is built from public fields only', () => {
  const ld = productJsonLd(deal, 'en');
  assert.equal(ld['@type'], 'Product');
  assert.equal(ld.offers.price, '1000.00');
  const text = JSON.stringify(ld);
  for (const word of ['cost', 'margin', 'phone', 'payout']) {
    assert.ok(!text.includes(word), word);
  }
});

test('the wizard math matches spec Appendix A', () => {
  const inputs = {
    price_paisa: 100_000,
    cost_paisa: 55_000,
    delivery_charge_paisa: 9_000,
    cod_fee_paisa: 1_000,
    return_loss_paisa: 11_000,
    delivery_rate: 0.7,
    fee_share: 0.2,
    estimated: [],
  };
  assert.equal(profitAt(inputs, 1000), 23_000);
  assert.equal(breakEvenAt(inputs, 1000)?.toFixed(3), '0.324');
  assert.equal(breakEvenAt(inputs, 5000), null);
  assert.equal(creatorEarns(100_000, 1200), 12_000);
});

test('the public network pages live on the static site; the app keeps only the media kit', () => {
  const base = new URL('../app/(network)/', import.meta.url);
  // Step 2.5: no server-rendered public page in the app (each address is a 301 to ecomsbd.com).
  for (const route of ['deals', 'deals/[slug]', 'u/[handle]', 'shop/[slug]', 'earn', 'o/[slug]']) {
    for (const prefix of ['', 'bn/']) {
      assert.throws(() => readFileSync(new URL(`${prefix}${route}/page.tsx`, base)), `${prefix}${route}`);
    }
  }
  // The static shells and pages that replaced them.
  for (const page of ['deals/page.site.tsx', 'earn/page.site.tsx', 'shell/deal/page.site.tsx', 'shell/store/page.site.tsx', 'shell/order/page.site.tsx', 'shell/shop/page.site.tsx']) {
    for (const prefix of ['', 'bn/']) {
      assert.ok(readFileSync(new URL(`${prefix}${page}`, base), 'utf8').includes("from '"), `${prefix}${page}`);
    }
  }
  // The media kit stays server-rendered on the app (the storefront shell sends it there).
  for (const prefix of ['', 'bn/']) {
    assert.ok(readFileSync(new URL(`${prefix}u/[handle]/media-kit/page.tsx`, base), 'utf8').includes('MediaKitView'));
  }
  assert.ok(readdirSync(new URL('../app/(network)', import.meta.url)).includes('views.tsx'));
  const config = readFileSync(new URL('../next.config.ts', import.meta.url), 'utf8');
  assert.doesNotMatch(config, /source: '\/@:handle'/);
});

test('public network links never prefetch (WP-M7.1: each prefetch is a Worker request)', () => {
  // On the Cloudflare free plan every RSC prefetch runs the Worker and counts
  // against 100,000 requests a day; a deals page shows 24 cards.
  const dir = new URL('../app/(network)/', import.meta.url);
  const files = readdirSync(dir, { recursive: true }).filter((f) => String(f).endsWith('.tsx'));
  for (const file of files) {
    const source = readFileSync(new URL(String(file).split(String.fromCharCode(92)).join('/'), dir), 'utf8');
    for (const tag of source.match(/<Link[^A-Za-z][^>]*>/g) ?? []) {
      assert.ok(tag.includes('prefetch={false}'), `${file}: ${tag.slice(0, 60)}`);
    }
  }
});

test('the Worker reads the visitor address from Cloudflare, never the leftmost X-Forwarded-For', () => {
  const headers = (values) => ({ get: (name) => values[name] ?? null });
  assert.equal(visitorAddress(headers({ 'cf-connecting-ip': '198.51.100.7', 'x-forwarded-for': '1.2.3.4' })), '198.51.100.7');
  assert.equal(visitorAddress(headers({ 'x-forwarded-for': '1.2.3.4, 198.51.100.7' })), '198.51.100.7');
  assert.equal(visitorAddress(headers({ 'x-forwarded-for': ' , ' })), null);
  assert.equal(visitorAddress(headers({})), null);
});

test('the order form posts through a signed Worker route (WP-M7.1 follow-up D3)', () => {
  const form = landingForm({ name: 'A', phone: '01700000052', ip: '6.6.6.6', listing_slug: 'other', extra: 1 });
  assert.deepEqual(form, { name: 'A', phone: '01700000052' });
  assert.equal(landingForm([1, 2]), null);
  assert.equal(landingForm('text'), null);

  const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8');
  const route = read('../app/(network)/o/[slug]/order/route.ts');
  assert.match(route, /export async function POST/);
  assert.match(route, /postLandingOrder\(slug, form, visitorAddress\(request\.headers\)/);
  assert.match(route, /'Cache-Control': 'no-store'/);
  assert.doesNotMatch(route, /fetch\(/);
  // WP "Static public site": the signing lives in lib/market-link.ts, shared with the site Worker.
  const network = read('../lib/market-link.ts') + read('../lib/network-api.ts');
  assert.match(network, /JSON\.stringify\(\{ \.\.\.form, listing_slug: slug, ip \}\)/);
  assert.match(network, /'x-market-signature': await signature\(key, `landing\.\$\{body\}`\)/);
  assert.doesNotMatch(network + route, /NEXT_PUBLIC_MARKET_LINK_HMAC_KEY/);
  const page = read('../app/(network)/landing-form.tsx');
  assert.match(page, /fetch\(`\/o\/\$\{encodeURIComponent\(slug\)\}\/order`/);
  assert.doesNotMatch(page, /landing-orders/);
  const go = read('../app/go/[code]/route.ts');
  assert.match(go, /visitorAddress\(request\.headers\)/);
  assert.doesNotMatch(go, /split\(','\)\[0\]/);
});
