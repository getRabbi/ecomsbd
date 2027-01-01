import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

import { DEAL_EVENTS } from '../lib/discovery.ts';
import { BRIEF_EVENTS, CREATOR_EVENTS, HIRE_SURFACES } from '../lib/hire-signals.ts';

/** V6 WP-H6.2: what a paid-work list showed, for the V5 discovery pipeline. */

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const api = read('../../backend/app/discovery/hire/signals.py');

test('the surfaces and their subject are the API’s', () => {
  const block = /^SURFACES = \{([^}]*)\}/m.exec(api)[1];
  const own = Object.fromEntries([...block.matchAll(/"(\w+)": (\w+)/g)].map((m) => [m[1], m[2]]));
  const subject = { BRIEF: 'campaign_id', CREATOR: 'creator_handle' };
  assert.deepEqual(
    { ...HIRE_SURFACES }, Object.fromEntries(Object.entries(own).map(([k, v]) => [k, subject[v]])),
  );
  for (const key of Object.values(subject)) assert.ok(api.includes(`raw.get("${key}")`), key);
  assert.deepEqual([BRIEF_EVENTS.subject, CREATOR_EVENTS.subject], ['campaign_id', 'creator_handle']);
  assert.deepEqual(DEAL_EVENTS, { path: '/discovery/events', subject: 'listing_id' });
  assert.match(read('../../backend/app/api/v1/hire_signals.py'), /prefix="\/hire"[\s\S]*post\("\/events"/);
});

test('every list reports what it showed under its own surface', () => {
  const used = {
    'app/(app)/(studio)/studio/opportunities/page.tsx': ['opportunities'],
    'components/hire/Intel.tsx': ['brief_creators'],
  };
  for (const [path, surfaces] of Object.entries(used)) {
    const source = read(path);
    for (const surface of surfaces) assert.ok(source.includes(`surface: '${surface}', request_id:`), `${path} ${surface}`);
  }
  // Find creators: the search and the week's creators are one list with its surface given to it.
  const found = read('components/seller/creators/Found.tsx');
  assert.match(found, /surface\?: 'explore' \| 'spotlight' \| null;/);
  assert.match(found, /events\.watch\(card\.handle, \{ surface, request_id: /);
  assert.match(read('components/seller/creators/MoreWays.tsx'), /=== '\/creators\/spotlight' \? 'spotlight'/);
  const brief = read('app/(app)/(studio)/studio/opportunities/[id]/page.tsx');
  assert.match(brief, /type: 'open', campaign_id: id, surface: 'opportunities'/);
});
