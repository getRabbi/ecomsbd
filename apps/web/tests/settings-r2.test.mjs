import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { SETTINGS_SECTIONS, appSettingsBn, appSettingsEn, percentToBps, settingsSection } from '../lib/app-settings.ts';

/** Round 2 F5: rich Settings for the Network and the Studio. */

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');

test('the Studio has the sections the round names, in order', () => {
  assert.deepEqual([...SETTINGS_SECTIONS], ['account', 'language', 'notifications', 'verification', 'receive', 'visibility', 'dealprefs', 'privacy', 'display']);
  assert.equal(settingsSection('receive'), 'receive');
  assert.equal(settingsSection('deals'), null, 'a section of the shop is not shown');
  assert.equal(settingsSection(null), null);
  for (const section of SETTINGS_SECTIONS) assert.ok(appSettingsEn[`set.sec.${section}`] && appSettingsBn[`set.sec.${section}`], section);
  assert.deepEqual(Object.keys(appSettingsBn).sort(), Object.keys(appSettingsEn).sort());
});

test('default commission is a percent from 1 to 100, sent as basis points', () => {
  assert.equal(percentToBps('12'), 1200);
  assert.equal(percentToBps('12,5'), 1250);
  assert.equal(percentToBps('0'), null);
  assert.equal(percentToBps('101'), null);
  assert.equal(percentToBps('abc'), null);
});

test('one page with a section list: side list on a desktop, list then section on a phone', async () => {
  const page = await read('../components/AppSettings.tsx');
  assert.match(page, /className="settingspage" data-open=/);
  assert.match(page, /href=\{`\$\{HREF\}\?s=\$\{section\}`\}/);
  const css = await read('../app/globals.css');
  assert.match(css, /\.settingspage\[data-open='true'\] \.settingspage__list,\n  \.settingspage\[data-open='false'\] \.settingspage__detail \{\n    display: none;/);
});

test('each section saves through an API; none points to support any more (Q-1)', async () => {
  const page = await read('../components/AppSettings.tsx');
  for (const call of [
    "api.patch('/account/notification-preferences', patch)",
    "api.put('/network/public-stats'",
    'return <PayoutMethod />;',
  ]) {
    assert.ok(page.includes(call), call);
  }
  for (const piece of ['<AccountSecurity />', '<PrivacyData />', '<LeaderboardCard />', '<FeedSettings open />', '<LocaleToggle />', '<Display />']) {
    assert.ok(page.includes(piece), piece);
  }
  assert.ok(!page.includes('SupportLine') && !page.includes('/ecomsbd-support'), 'no "Contact support" lines');
});

test('"Verify your account" opens the Verification section; the receive method item opens its section', async () => {
  const personas = await read('../lib/personas.ts');
  assert.match(personas, /'\/studio\/settings\?s=verification' : '\/creators\/account\?s=verification'/);
  assert.match(personas, /receive_method: '\/studio\/settings\?s=receive'/);
});
