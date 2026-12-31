import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { test } from 'node:test';

const root = new URL('..', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1');
const src = (file) => readFileSync(join(root, file), 'utf8');

function walk(dir, out = []) {
  for (const name of readdirSync(dir)) {
    if (name === 'node_modules' || name.startsWith('.')) continue;
    const full = join(dir, name);
    if (statSync(full).isDirectory()) walk(full, out);
    else if (/\.(tsx?|mjs)$/.test(name)) out.push(full);
  }
  return out;
}

test('P6: no window.confirm() left; Confirm and Toaster sit in the workspace layout', () => {
  const offenders = [...walk(join(root, 'app')), ...walk(join(root, 'components')), ...walk(join(root, 'lib'))]
    .filter((file) => !file.includes('liquid-glass') && !file.endsWith('Confirm.tsx'))
    .filter((file) => readFileSync(file, 'utf8').includes('window.confirm('));
  assert.deepEqual(offenders, []);
  const layout = src('app/(app)/layout.tsx');
  assert.match(layout, /<Toaster \/>/);
  assert.match(layout, /<ConfirmHost \/>/);
});

test('P6: kit parts outside the index come from their own files, only in kit-entry', () => {
  const entry = src('components/glass/kit-entry.ts');
  assert.match(entry, /from '@\/components\/liquid-glass\/glass-toast'/);
  assert.match(entry, /from '@\/components\/liquid-glass\/controls\/Switch'/);
  for (const file of ['Tabs.tsx', 'Switch.tsx', 'toast.tsx']) {
    const body = src(`components/glass/${file}`);
    assert.match(body, /useKit\(\)/, file);
    assert.doesNotMatch(body, /from '@\/components\/liquid-glass/, file);
  }
});

test('P6: "Kom effect" in both Settings pages; plain buttons on Home', () => {
  const settings = src('components/AccountParts.tsx');
  assert.match(settings, /glass:lite/);
  assert.match(settings, /dataset\.glass/);
  assert.match(src('components/AppSettings.tsx'), /<Display \/>/);
  assert.match(src('components/seller/settings/SellerSettings.tsx'), /= useLiteGlass\(\);[\s\S]*testId="settings-kom"/);
  // Marketplace V2 (D12): content stays solid, so the main action of a card is an ordinary button.
  for (const file of ['MatchDeck.tsx', 'StudioHome.tsx', 'DealCards.tsx', 'actions.tsx']) assert.doesNotMatch(src(`components/market-v2/${file}`), /GlassActionButton|useKit/, file);
});
