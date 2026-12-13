import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';

test('the vendored Liquid Glass kit is byte-for-byte upstream', () => {
  const run = spawnSync(process.execPath, ['scripts/glass-kit.mjs', 'verify'], { encoding: 'utf8' });
  assert.equal(run.status, 0, run.stderr);
});
