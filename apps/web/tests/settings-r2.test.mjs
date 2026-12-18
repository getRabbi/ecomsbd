import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

import { SETTINGS_SECTIONS, appSettingsBn, appSettingsEn, percentToBps, settingsSection } from '../lib/app-settings.ts';

/** Round 2 F5: rich Settings for the Network and the Studio. */

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');

test('the Network and the Studio have the sections the round names, in order', () => {
  assert.deepEqual(
    [...SETTINGS_SECTIONS.network],
    ['account', 'language', 'notifications', 'verification', 'team', 'deals', 'paying', 'plan', 'privacy', 'display', 'workstation'],
  );
  assert.deepEqual(
    [...SETTINGS_SECTIONS.studio],
    ['account', 'language', 'notifications', 'verification', 'receive', 'visibility', 'dealprefs', 'privacy', 'display'],
  );
  assert.equal(settingsSection('network', 'deals'), 'deals');
  assert.equal(settingsSection('studio', 'deals'), null, 'a section of the other app is not shown');
  assert.equal(settingsSection('studio', null), null);
  for (const app of ['network', 'studio']) {
    for (const section of SETTINGS_SECTIONS[app]) assert.ok(appSettingsEn[`set.sec.${section}`] && appSettingsBn[`set.sec.${section}`], section);
  }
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
  assert.match(page, /href=\{`\$\{base\}\?s=\$\{section\}`\}/);
  const css = await read('../app/globals.css');
  assert.match(css, /\.settingspage\[data-open='true'\] \.settingspage__list,\n  \.settingspage\[data-open='false'\] \.settingspage__detail \{\n    display: none;/);
});

test('each section saves through an API; none points to support any more (Q-1)', async () => {
  const page = await read('../components/AppSettings.tsx');
  for (const call of [
    "api.patch('/account/notification-preferences', patch)",
    "api.patch('/market/settings', { default_terms: { basis: 'PERCENT', rate_bps: bps } })",
    "api.put('/network/public-stats'",
    "useApi<ReceiveMethod>('/market/creator/receive-method')",
  ]) {
    assert.ok(page.includes(call), call);
  }
  for (const piece of ['<AccountSecurity />', '<PrivacyData />', '<VerificationCard />', '<LeaderboardCard />', '<FeedSettings open />', '<LocaleToggle />', 'glass:lite']) {
    assert.ok(page.includes(piece), piece);
  }
  assert.match(page, /case 'paying':\n      return <PayingNote editable=\{mayEditShopProfile\(me, can\)\} \/>;/);
  assert.ok(!page.includes('SupportLine') && !page.includes('/ecomsbd-support'), 'no "Contact support" lines');
  assert.match(page, /href="\/dashboard"[^>]*data-testid="settings-open-workstation"/);
});

test('"Verify your account" opens the Verification section; the receive method item opens its section', async () => {
  const personas = await read('../lib/personas.ts');
  assert.match(personas, /'\/studio\/settings\?s=verification' : '\/creators\/account\?s=verification'/);
  assert.match(personas, /receive_method: '\/studio\/settings\?s=receive'/);
});
