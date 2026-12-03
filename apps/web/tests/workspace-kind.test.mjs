import assert from 'node:assert/strict';
import test from 'node:test';

import { workspaceKind } from '../lib/me.ts';

const shop = (kind) => ({
  id: 't1',
  name: 'Noor Fashion',
  role: 'OWNER',
  onboarding_complete: true,
  ...(kind === undefined ? {} : { kind }),
});

test('an older API without kind means a shop', () => {
  assert.equal(workspaceKind(shop()), 'SELLER');
  assert.equal(workspaceKind(undefined), 'SELLER');
});

test('reads SELLER and CREATOR', () => {
  assert.equal(workspaceKind(shop('SELLER')), 'SELLER');
  assert.equal(workspaceKind(shop('CREATOR')), 'CREATOR');
});

test('an unknown kind falls back to a shop', () => {
  assert.equal(workspaceKind(shop('PLATFORM')), 'SELLER');
});
