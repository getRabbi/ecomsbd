import assert from 'node:assert/strict';
import { test } from 'node:test';

import { goTarget } from '../lib/market-link.ts';

/** Listings (L-1 B6, L-2 … L-3): `/go` for WEBSITE deals, then the wizard and pages. */

const ok = (data) => ({ ok: true, status: 200, data });

test('B6: /go sends a WEBSITE deal to the shop page, only over https', () => {
  const page = 'https://noorfashion.com.bd/products/panjabi?x=1';
  assert.equal(goTarget(ok({ kind: 'REDIRECT', url: page, handle: 'rima', promo_code: 'RIMA10' })), page);
  assert.equal(
    goTarget(ok({ kind: 'REDIRECT', url: 'https://www.facebook.com/noor/posts/123', handle: null, promo_code: null })),
    'https://www.facebook.com/noor/posts/123',
  );
  for (const url of ['http://noor.com/x', 'javascript:alert(1)', 'https://', '//evil.com/x', 'https://evil com/x']) {
    assert.equal(goTarget(ok({ kind: 'REDIRECT', url, handle: null, promo_code: null })), '/deals', url);
  }
  // A fallback never leaves ecomsbd.com, even with an https url.
  assert.equal(goTarget(ok({ kind: 'FALLBACK', url: page, handle: null, promo_code: 'X' })), '/deals');
  assert.equal(goTarget(ok({ kind: 'REDIRECT', url: 'https://wa.me/8801700000001', handle: null, promo_code: null })), 'https://wa.me/8801700000001');
});
