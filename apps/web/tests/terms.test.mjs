import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

import { policyDate } from '../app/privacy-policy/content.ts';
import { termsHeading, termsSections } from '../app/terms/content.ts';

// Launch run 13 D3. Draft, pending legal review (docs/launch/LAUNCH_STATUS.md).

test('the date a reader sees is the one the page carries', async () => {
  assert.equal(policyDate('2027-01-01', 'en'), '1 January 2027');
  assert.equal(policyDate('2026-12-31', 'bn'), '৩১ ডিসেম্বর ২০২৬');
  for (const page of ['../app/terms/terms.tsx', '../app/privacy-policy/policy.tsx']) assert.match(await readFile(new URL(page, import.meta.url), 'utf8'), /<time dateTime=\{(termsUpdated|updated)\}>\{policyDate\(\1, locale\)\}<\/time>/);
});

test('every section reads in English and Bangla', () => {
  assert.ok(termsSections.length >= 10);
  const ids = new Set();
  for (const section of termsSections) {
    assert.ok(!ids.has(section.id), `unique id ${section.id}`);
    ids.add(section.id);
    for (const locale of ['en', 'bn']) {
      const part = section[locale];
      assert.ok(part.title.trim(), `${section.id} ${locale} title`);
      assert.ok(part.paragraphs.length > 0, `${section.id} ${locale} text`);
    }
    assert.equal(section.en.paragraphs.length, section.bn.paragraphs.length, `${section.id}: same paragraphs`);
  }
  assert.ok(termsHeading.en.title && termsHeading.bn.title);
});

test('the terms say what the operator asked them to say', () => {
  const en = termsSections.map((section) => [section.en.title, ...section.en.paragraphs].join(' ')).join(' ');
  assert.doesNotMatch(en, /Free Launch|paid plan/i);
  // Audit phase 2: the rates stand on the Fees page with their date. A rate typed here went stale on its day.
  assert.match(en, /The Fees page shows the rate of each plan and the date it counts from/);
  assert.match(en, /VAT is included in the fee/);
  for (const locale of ['en', 'bn']) {
    const price = termsSections.find((section) => section.id === 'price')[locale].paragraphs.join(' ');
    assert.doesNotMatch(price, /[0-9০-৯]+\s?%/, `${locale}: no rate is typed into the terms`);
    assert.doesNotMatch(price, /free today|এখন ফ্রি/, `${locale}: SMS and calls are counted by plan`);
  }
  assert.match(en, /a plan does not renew by itself/);
  assert.match(en, /Creators pay us no fee/);
  assert.match(en, /belong to you/);
  assert.match(en, /Courier accounts are yours/);
  assert.match(en, /your own account with that courier/);
  assert.match(en, /No guarantee of delivery/);
  assert.match(en, /We do not guarantee that a courier/);
  assert.doesNotMatch(en, /scalemyprints/);
});

test('the terms are linked from the site footer, sign-up and the legal pages', async () => {
  const read = (path) => readFile(new URL(path, import.meta.url), 'utf8');
  assert.match(await read('../app/ecomsbd/home.tsx'), /termsPath\[locale\]/);
  const signUp = await read('../components/login/SignUp.tsx');
  assert.match(signUp, /data-testid="signup-terms"/);
  assert.match(signUp, /LEGAL\.terms\[/);
  assert.match(await read('../lib/legal-paths.ts'), /terms: \{[^}]*'\/terms'[^}]*'\/terms\/bn'/);
  for (const page of ['../app/privacy-policy/policy.tsx', '../app/account-deletion/deletion.tsx']) {
    assert.match(await read(page), /'\/terms\/bn' : '\/terms'/, page);
  }
  assert.match(await read('../app/sitemap.ts'), /\/terms\/bn/);
});
