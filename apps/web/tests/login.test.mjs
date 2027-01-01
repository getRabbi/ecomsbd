import assert from 'node:assert/strict';
import { existsSync, readFileSync, statSync } from 'node:fs';
import { readdir, readFile } from 'node:fs/promises';
import { dirname, join, relative, resolve, sep } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

import {
  aboutAddress,
  aboutSignUp,
  carryAddress,
  chromeIntent,
  clock,
  emailOk,
  inAppBrowser,
  isGmail,
  loginWay,
  meantEmail,
  oneAtATime,
  passwordLeft,
  refusal,
  stepIn,
  toStep,
} from '../lib/login.ts';
import { loginWords } from '../lib/login-words.ts';
import { pageName, safeNextPath } from '../lib/nav.ts';

/** S5: the login pages (docs/build/HOMEPAGE_LOGIN_FINAL_PROMPT.md, D15 to D28). */

const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');
const part = (name) => read(`../components/login/${name}`);

test('what Supabase answers becomes one sentence for the person', () => {
  const kind = (error) => refusal(error).kind;
  assert.equal(kind({ code: 'invalid_credentials', status: 400 }), 'mismatch');
  assert.equal(kind({ code: 'email_not_confirmed', status: 400 }), 'unconfirmed');
  assert.equal(kind({ code: 'weak_password', status: 422 }), 'weak');
  assert.equal(kind({ code: 'email_address_invalid', status: 400 }), 'badEmail');
  assert.equal(kind({ name: 'AuthRetryableFetchError', status: 0, message: 'Failed to fetch' }), 'offline');
  // A server that answers with an error is not "no internet".
  assert.equal(kind({ name: 'AuthRetryableFetchError', status: 502 }), 'other');
  assert.equal(kind({ code: 'over_email_send_rate_limit', status: 429 }), 'mailWait');
  assert.deepEqual(refusal({ status: 429, message: 'you can only request this after 45 seconds.' }), { kind: 'wait', seconds: 45 });
  assert.deepEqual(refusal({ code: 'over_request_rate_limit', status: 429 }), { kind: 'wait', seconds: 60 });
  assert.equal(clock(45), '0:45');
  assert.equal(clock(125), '2:05');
});

test('sign-up, code and reset answer the same for a known and an unknown address', async () => {
  // The code: Supabase refuses an unknown address, and a second mail within a minute for a known one.
  const unknown = { code: 'otp_disabled', status: 422, message: 'Signups not allowed for otp' };
  const again = { code: 'over_email_send_rate_limit', status: 429, message: 'after 51 seconds' };
  for (const error of [null, unknown, again, { code: 'user_not_found', status: 400 }, { status: 500 }]) assert.equal(aboutAddress(error), 'sent');
  for (const error of [null, again, { code: 'user_already_exists', status: 422 }, { code: 'email_exists', status: 422 }]) {
    assert.equal(aboutSignUp(error), 'sent');
  }
  // What has nothing to do with the address is told.
  assert.equal(aboutSignUp({ code: 'weak_password', status: 422 }).kind, 'weak');
  assert.equal(aboutSignUp({ status: 500 }).kind, 'other');
  assert.equal(aboutAddress({ status: 0, message: 'Failed to fetch' }).kind, 'offline');
  assert.equal(aboutAddress({ status: 429, code: 'over_request_rate_limit' }).kind, 'wait');

  // All three forms ask these two, and no form looks at who is known.
  assert.match(await part('LogIn.tsx'), /signInWithOtp\(\{[\s\S]*?shouldCreateUser: false[\s\S]*?aboutAddress\(error\)/);
  assert.match(await part('Forgot.tsx'), /resetPasswordForEmail\([\s\S]*?aboutAddress\(error\)/);
  const signUp = await part('SignUp.tsx');
  assert.match(signUp, /aboutSignUp\(error\)/);
  assert.doesNotMatch(signUp, /identities/);
  for (const lang of ['en', 'bn']) {
    for (const said of [loginWords[lang].code.sentIf, loginWords[lang].reset.sentIf]) assert.match(said.join('X'), lang === 'en' ? /^If X has an account, / : /^X এ অ্যাকাউন্ট থাকলে /);
  }
});

test('the slips we see most are asked about, never changed silently', () => {
  assert.equal(meantEmail('rima@gmial.com'), 'rima@gmail.com');
  assert.equal(meantEmail(' Rima@GMAIL.CON '), 'Rima@gmail.com');
  assert.equal(meantEmail('rima@gmail.com'), null);
  assert.equal(meantEmail('rima@shop.example'), null);
  assert.equal(meantEmail('@gmial.com'), null);
  for (const good of ['a@b.co', ' name@gmail.com ']) assert.ok(emailOk(good), good);
  for (const bad of ['', 'name', 'name@', 'name@gmail', 'na me@gmail.com']) assert.ok(!emailOk(bad), bad);
  assert.ok(isGmail('A@Gmail.com'));
  assert.ok(!isGmail('a@notgmail.com'));
});

test('the password counts down from eight', () => {
  assert.deepEqual(['', 'abc', 'abcdefgh', 'abcdefghij'].map(passwordLeft), [8, 5, 0, 0]);
});

test('a second and third click while one request is on its way send nothing', async () => {
  const seen = [];
  let sent = 0;
  let answer;
  const run = oneAtATime((busy) => seen.push(busy));
  const work = () => new Promise((done) => { sent += 1; answer = done; });
  const first = run(work);
  await run(work);
  await run(work);
  assert.equal(sent, 1);
  answer();
  await first;
  // A failure frees the button too.
  await assert.rejects(run(async () => { throw new Error('no'); }));
  const last = run(work);
  answer();
  await last;
  assert.equal(sent, 2);
  assert.deepEqual(seen, [true, false, true, false, true, false]);
  for (const file of ['LogIn.tsx', 'SignUp.tsx', 'EnterCode.tsx', 'Forgot.tsx', 'NewPassword.tsx']) assert.match(await part(file), /useRequest\(\)/, file);
});

test('each step has its own address, so the back button goes one step back', async () => {
  assert.equal(stepIn(''), 'login');
  assert.equal(stepIn('?mode=signup&as=seller'), 'signup');
  assert.equal(stepIn('?mode=admin'), 'login');
  const signUp = '?mode=signup&as=creator&next=%2Fstudio%3Fref%3Drima&ref=ABCD2345';
  const code = toStep(signUp, 'verify');
  assert.equal(stepIn(code), 'verify');
  // Who is joining, where to go and the shop's invite stay with every step.
  for (const step of ['login', 'reset', 'verify', 'signup']) {
    const q = new URLSearchParams(toStep(signUp, step));
    assert.equal(stepIn(`?${q}`), step);
    assert.deepEqual([q.get('as'), q.get('next'), q.get('ref')], ['creator', '/studio?ref=rima', 'ABCD2345']);
  }
  assert.equal(toStep('?expired=1&error=access_denied', 'login'), '');
  assert.match(await part('arrival.ts'), /history\.pushState\(null, ''/);
  assert.match(await part('arrival.ts'), /addEventListener\('popstate'/);
});

test('only a path of our own is followed after login', async () => {
  assert.equal(safeNextPath('/creators/money'), '/creators/money');
  for (const bad of ['//evil.example', 'https://evil.example', '/\\evil.example', '/sign-in', 'creators', '']) assert.equal(safeNextPath(bad), null, bad);
  const arrival = await part('arrival.ts');
  assert.match(arrival, /queryNext = \(\): string \| null => safeNextPath\(/);
  // What was kept in the tab is checked again: storage is not trusted either.
  assert.match(arrival, /return safeNextPath\(window\.sessionStorage\.getItem\(NEXT_KEY\)\)/);
  assert.equal(pageName('/creators/money'), 'nav.payments');
  assert.equal(pageName('/home'), null);
});

test('the role survives the e-mail, Google and another browser', async () => {
  // E-mail: on the user. Google and Apple: in this tab. Chrome from inside Facebook: in the address.
  assert.match(await part('SignUp.tsx'), /data: \{ signup_intent: role \}/);
  assert.match(await part('SignUp.tsx'), /stashRole\(role\)/);
  const page = await read('../app/sign-in/page.tsx');
  assert.match(page, /const told = picked \?\? signupRole\(session\.user\?\.user_metadata\?\.signup_intent\)/);
  // Saved once: with a finished shop or Studio in this browser, no login waits for it again.
  assert.match(page, /const intent = picked \|\| !readPref\(readyKey\(session\.user\.id\)\) \? told : null;/);
  const url = new URL(carryAddress('https://app.example/sign-in?mode=signup&next=%2Fstudio&error=x&code=abc#frag', { role: 'creator', lang: 'bn' }));
  assert.deepEqual(Object.fromEntries(url.searchParams), { mode: 'signup', next: '/studio', as: 'creator', lang: 'bn' });
  assert.equal(url.hash, '');
});

test('inside Facebook, Messenger and Instagram the page opens itself in Chrome', () => {
  const android = 'Mozilla/5.0 (Linux; Android 14) Chrome/120 Mobile Safari/537.36';
  assert.deepEqual(inAppBrowser(`${android} [FB_IAB/FB4A;FBAV/450.0]`), { app: 'Facebook', android: true });
  assert.deepEqual(inAppBrowser(`${android} [FB_IAB/Orca-Android;FBAV/440.0]`), { app: 'Messenger', android: true });
  assert.deepEqual(inAppBrowser('Mozilla/5.0 (iPhone) Mobile/15E148 Instagram 310.0'), { app: 'Instagram', android: false });
  assert.equal(inAppBrowser(android), null);
  const link = chromeIntent('https://app.example/sign-in?as=seller&lang=bn');
  assert.match(link, /^intent:\/\/app\.example\/sign-in\?as=seller&lang=bn#Intent;scheme=https;package=com\.android\.chrome;/);
  assert.match(link, /S\.browser_fallback_url=https%3A%2F%2Fapp\.example%2Fsign-in%3Fas%3Dseller%26lang%3Dbn;end$/);
});

test('the way used last time is one of four words, kept on this device', async () => {
  assert.equal(loginWay('google'), 'google');
  assert.equal(loginWay('rima@example.com'), null);
  assert.equal(loginWay(null), null);
  // It counts once somebody is in, not when they try.
  assert.match(await read('../app/sign-in/page.tsx'), /keepWay\(\)/);
});

test('every sentence is there in both languages, with the same blanks', () => {
  const walk = (en, bn, at) => {
    assert.equal(typeof bn, typeof en, at);
    if (typeof en === 'string') {
      assert.deepEqual((bn.match(/\{\w+\}/g) ?? []).sort(), (en.match(/\{\w+\}/g) ?? []).sort(), at);
      assert.doesNotMatch(en, /[ঀ-৿]/, at);
      assert.doesNotMatch(bn, /[0-9]/, `${at}: Bangla digits`);
      // D15: one word for it, everywhere.
      assert.doesNotMatch(`${en} ${bn}`, /\bsign(ed)?[ -]?(in|out|up)\b|সাইন/i, at);
      return;
    }
    assert.deepEqual(Object.keys(bn), Object.keys(en), at);
    for (const key of Object.keys(en)) walk(en[key], bn[key], `${at}.${key}`);
  };
  walk(loginWords.en, loginWords.bn, 'words');
});

test('the main button never goes pale: it is held back only while waiting', async () => {
  const parts = await part('parts.tsx');
  const go = parts.slice(parts.indexOf('export function Go('), parts.indexOf('export function Plain('));
  assert.doesNotMatch(go, /[^-]disabled=/);
  assert.match(go, /aria-disabled/);
  // Code login and the bot check are off until their switches are set.
  const config = await read('../lib/config.ts');
  assert.match(config, /emailCodeLogin: process\.env\.NEXT_PUBLIC_EMAIL_CODE_LOGIN === 'true'/);
  assert.match(await read('../lib/bot-check.ts'), /turnstileSiteKey/);
});

test('nothing secret is kept, logged or put into an address', async () => {
  for (const file of await readdir(new URL('../components/login/', import.meta.url))) {
    if (!/\.tsx?$/.test(file)) continue;
    const text = await part(file);
    assert.doesNotMatch(text, /console\.(log|info|debug)\(/, file);
    assert.doesNotMatch(text, /(setItem|writePref|searchParams\.set)\([^)]*(password|token)/i, file);
  }
});

test('the login pages and the index never load the app\'s dictionary', () => {
  const root = fileURLToPath(new URL('..', import.meta.url));
  const file = (path) => ['', '.ts', '.tsx', '/index.ts', '/index.tsx'].map((end) => path + end).find((p) => existsSync(p) && statSync(p).isFile());
  const seen = new Set();
  const walk = (path) => {
    if (seen.has(path)) return;
    seen.add(path);
    // `import type` is gone before the browser; `import()` is fetched on demand.
    for (const [, spec] of readFileSync(path, 'utf8').matchAll(/^(?:import|export)\s+(?!type\b)(?:[^'";]*?\sfrom\s+)?'([@.][^']+)'/gm)) {
      const next = file(spec.startsWith('@/') ? join(root, spec.slice(2)) : resolve(dirname(path), spec));
      if (next && /\.tsx?$/.test(next)) walk(next);
    }
  };
  for (const entry of ['app/sign-in/page.tsx', 'app/sign-in/layout.tsx', 'app/reset-password/page.tsx', 'app/reset-password/layout.tsx', 'app/page.tsx']) walk(join(root, entry));
  const reached = [...seen].map((path) => relative(root, path).split(sep).join('/'));
  assert.ok(reached.includes('lib/session.tsx') && reached.length > 20, reached.join(', '));
  // Their `t` answers with the key, so nothing that asks it may be drawn here.
  for (const path of reached) {
    assert.ok(!['lib/i18n.ts', 'components/ui.tsx'].includes(path), path);
    assert.doesNotMatch(readFileSync(join(root, path), 'utf8'), /\{[^}]*\bt\b[^}]*\} = useSession\(\)/, path);
  }
  assert.match(readFileSync(join(root, 'app/(app)/layout.tsx'), 'utf8'), /<SessionProvider say=\{translate\}>/);
});
