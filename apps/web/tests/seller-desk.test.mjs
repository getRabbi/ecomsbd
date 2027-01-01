import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { test } from 'node:test';

import { createGetHub, firstReads } from '../lib/get-hub.ts';
import { cellNames } from '../lib/phone-tables.ts';
import { groupOf, hourOf, isQuiet, mutedAfter, NIGHT, panelOf, SETTINGS_GROUPS, SETTINGS_PANELS } from '../lib/seller-settings.ts';
import { sellerBn, sellerEn } from '../lib/seller-strings.ts';
import { asSellerOrder, buyerPast, DESK_STEPS, fromWhere } from '../lib/workstation.ts';

/** Seller app final, S7: the Workstation's first screen, one Settings page, tables on a phone, the first read. */
const src = (file) => readFileSync(new URL(`../${file}`, import.meta.url), 'utf8');

// ----------------------------------------------------------------- Workstation ---

test('D21: the steps of the day are the ones the API filters orders by', () => {
  const desk = readFileSync(new URL('../../../backend/app/orders/desk.py', import.meta.url), 'utf8');
  for (const step of DESK_STEPS) assert.ok(desk.includes(`"${step}"`), step);
});

test('a buyer is new, takes the parcels, or sends them back', () => {
  assert.deepEqual(buyerPast({ taken: 0, came_back: 0 }), { tone: 'plain', key: 'new', n: 0, all: 0 });
  assert.deepEqual(buyerPast({ taken: 3, came_back: 0 }), { tone: 'good', key: 'taken', n: 3, all: 3 });
  assert.deepEqual(buyerPast({ taken: 3, came_back: 1 }), { tone: 'wait', key: 'back', n: 1, all: 4 });
  // Half or more came back: red.
  assert.deepEqual(buyerPast({ taken: 1, came_back: 1 }), { tone: 'bad', key: 'back', n: 1, all: 2 });
});

test('an order without a creator says where it came from, and opens in the same panel', () => {
  assert.deepEqual(['MESSENGER', 'WHATSAPP', 'API', 'CSV_IMPORT', 'MANUAL', 'NEW_ONE'].map(fromWhere), ['facebook', 'whatsapp', 'website', 'file', 'hand', 'hand']);
  const order = asSellerOrder({ id: 'o', channel: 'MESSENGER', creator: null, taken: 0, came_back: 0 });
  assert.deepEqual([order.creator, order.parcel, order.commission_paisa], [{ name: null, handle: null }, 'NOT_BOOKED', null]);
});

// -------------------------------------------------------------------- Settings ---

test('D22: every old address of Settings opens its group, and some open a panel', () => {
  assert.deepEqual(SETTINGS_GROUPS.map(groupOf), [...SETTINGS_GROUPS]);
  const old = { deals: 'work', paying: 'work', notifications: 'alerts', team: 'people', verification: 'account', language: 'account', privacy: 'account', display: 'account', workstation: 'orders' };
  for (const [section, group] of Object.entries(old)) assert.equal(groupOf(section), group, section);
  assert.deepEqual([groupOf(null), groupOf('nothing')], [null, null]);
  assert.deepEqual(SETTINGS_PANELS.map((panel) => panelOf(panel, null)), [...SETTINGS_PANELS]);
  assert.deepEqual([panelOf(null, 'verification'), panelOf(null, 'privacy'), panelOf('shop', 'verification'), panelOf('x', 'team')], ['verify', 'data', 'shop', null]);
});

test('a kind of notice goes off and on alone; quiet hours are both or none', () => {
  assert.deepEqual(mutedAfter([], 'MONEY', false), ['MONEY']);
  assert.deepEqual(mutedAfter(['MONEY'], 'MONEY', false), ['MONEY'], 'never twice');
  assert.deepEqual(mutedAfter(['MONEY', 'ORDER'], 'MONEY', true), ['ORDER']);
  assert.ok(isQuiet(NIGHT.quiet_hours_start, NIGHT.quiet_hours_end) && isQuiet(0, 6), 'midnight is an hour too');
  assert.ok(!isQuiet(null, null) && !isQuiet(22, null));
});

test('the hours are said on a twelve-hour clock in both languages', () => {
  assert.deepEqual([0, 4, 5, 11, 12, 15, 16, 17, 18, 19, 20, 23].map((hour) => Object.values(hourOf(hour)).join(' ')), [
    '12 night', '4 night', '5 morning', '11 morning', '12 noon', '3 noon', '4 afternoon', '5 afternoon', '6 evening', '7 evening', '8 night', '11 night',
  ]);
  for (const part of ['night', 'morning', 'noon', 'afternoon', 'evening']) assert.ok(sellerEn[`s.set.hour.${part}`].includes('{h}') && sellerBn[`s.set.hour.${part}`].includes('{h}'), part);
});

const real = createRequire(import.meta.url);
const ts = real('typescript');

/** `useSaved` with React's state kept in a list, and a server that answers as told. */
function saved(server, answer) {
  const { outputText } = ts.transpileModule(src('components/seller/settings/rows.tsx'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022, esModuleInterop: true },
  });
  const state = [];
  let at = 0;
  const react = {
    ...real('react'),
    useState: (first) => {
      const i = at++;
      if (!(i in state)) state[i] = first;
      return [state[i], (next) => (state[i] = typeof next === 'function' ? next(state[i]) : next)];
    },
  };
  const stubs = {
    react,
    '@/lib/api': { api: { patch: server } },
    '@/lib/orders': { errorMessage: (error) => error.message },
    '@/lib/session': { useSession: () => ({ t: (key) => key, locale: 'en' }) },
    '@/lib/useApi': { useApi: () => ({ data: answer, error: null, reload: () => undefined }) },
  };
  const out = {};
  new Function('require', 'exports', outputText)((name) => stubs[name] ?? (name.startsWith('@/') || name.startsWith('.') ? new Proxy({}, { get: () => () => null }) : real(name)), out);
  return () => {
    at = 0;
    return out.useSaved('/account/notification-preferences');
  };
}

test('notification switches save the moment they change, and come back when the server refuses', async () => {
  const sent = [];
  let refuse = false;
  const render = saved(
    async (path, body) => {
      sent.push([path, body]);
      if (refuse) throw new Error('no');
    },
    { push_enabled: true, sms_enabled: false, muted_categories: [] },
  );
  const saving = render().change({ sms_enabled: true });
  assert.equal(render().data.sms_enabled, true, 'shown before the answer');
  assert.equal(await saving, true);
  assert.deepEqual(sent, [['/account/notification-preferences', { sms_enabled: true }]]);
  assert.equal(render().data.sms_enabled, true);
  assert.equal(render().said.props.role, 'status');
  // The next switch adds to the first; only what changed is sent.
  await render().change({ muted_categories: mutedAfter(render().data.muted_categories, 'MONEY', false) });
  assert.deepEqual(sent.at(-1)[1], { muted_categories: ['MONEY'] });
  assert.deepEqual([render().data.sms_enabled, render().data.muted_categories], [true, ['MONEY']]);
  // Refused: the switch goes back and the reason is said.
  refuse = true;
  assert.equal(await render().change({ push_enabled: false }), false);
  assert.equal(render().data.push_enabled, true);
  assert.deepEqual([render().said.props.role, render().said.props.children], ['alert', 'no']);
  const page = src('components/seller/settings/SellerSettings.tsx');
  for (const id of ['settings-push', 'settings-sms', 'settings-quiet', 'settings-cat-']) assert.ok(page.includes(id), id);
});

// ------------------------------------------------------------ tables on a phone ---

test('M4: every value of a row has the name of its column', () => {
  const head = (text, span = 1) => ({ text, span });
  assert.deepEqual(cellNames([head('Order'), head('Buyer'), head('')], [1, 1, 1]), ['Order', 'Buyer', '']);
  // A head over two columns names both; a cell over two has no single name, and the next keeps its own.
  assert.deepEqual(cellNames([head('Money', 2), head('Day')], [1, 1, 1]), ['Money', 'Money', 'Day']);
  assert.deepEqual(cellNames([head('A'), head('B'), head('C')], [2, 1]), ['', 'C']);
  assert.deepEqual(cellNames([], [1, 1]), ['', '']);
  assert.match(src('components/shell.tsx'), /<PhoneTables \/>/);
});

// -------------------------------------------------------------- the first read ---

test('the first read of a main screen leaves with the app, only for the plain address', () => {
  assert.deepEqual(firstReads('/home', ''), [['/market/seller-home']]);
  assert.deepEqual(firstReads('/dashboard/', ''), [['/workstation/today']]);
  assert.deepEqual([firstReads('/creators/work', '?tab=requests'), firstReads('/studio', '?a=1'), firstReads('/orders', '')], [[], [], []]);
  // The same words the screens ask with, or the answer would never be used.
  for (const [path, file] of [['/home', 'components/seller/home/SellerHome.tsx'], ['/creators/money', 'components/seller/money/SellerMoney.tsx'], ['/dashboard', 'components/seller/desk/WorkstationToday.tsx']]) {
    assert.ok(src(file).includes(`'${firstReads(path, '')[0][0]}'`), file);
  }
  const studio = src('app/(app)/(studio)/studio/page.tsx') + src('components/market-v2/StudioHome.tsx');
  for (const [path] of firstReads('/studio', '')) assert.ok(studio.includes(`'${path}'`), path);
});

test('a read that left early answers the screen once it asks, and a failed one is asked again', async () => {
  const asked = [];
  let fail = true;
  const hub = createGetHub({
    one: async (path) => {
      asked.push(path);
      if (path === '/b' && fail) throw new Error('down');
      return path;
    },
    partPath: () => null,
    batch: async () => new Response(''),
    boot: async () => new Response(''),
    settle: async (_, body) => body,
    windowMs: 1,
    keepMs: 1000,
  });
  hub.startBoot('network', 'me', [['/a'], ['/b']]);
  assert.equal(await hub.get('/a'), '/a');
  assert.equal(asked.filter((path) => path === '/a').length, 1);
  await assert.rejects(hub.get('/b'));
  fail = false;
  hub.forget();
  assert.equal(await hub.get('/b'), '/b');
});
