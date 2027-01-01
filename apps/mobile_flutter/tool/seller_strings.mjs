// Writes lib/l10n/seller_final_strings.dart: the seller app's words on the phone, taken from
// the web's own dictionaries. Run it after a change of either side:
//
//   node --experimental-strip-types --no-warnings tool/seller_strings.mjs
//
// It copies every key that the seller screens use and the app does not have yet, and fails
// when a key exists on neither side. Run `dart format` on the file afterwards.
import fs from 'node:fs';
import { registerHooks } from 'node:module';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const app = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const lib = path.join(app, 'lib');
const web = path.resolve(app, '../web/lib');
const target = path.join(lib, 'l10n', 'seller_final_strings.dart');

/** The tab names have their own keys: the web calls the same places by `nav.*`. */
const TABS = { home: 'nav.home', creators: 'nav.creators', work: 'nav.work', orders: 'nav.orders', payments: 'nav.payments', messages: 'nav.messages', shop: 's.shop.title' };

// The web's own imports have no file ending; Node wants one.
registerHooks({
  resolve: (name, context, next) => {
    try {
      return next(name, context);
    } catch (error) {
      if (!name.startsWith('.')) throw error;
      return next(`${name}.ts`, context);
    }
  },
});

const words = { en: {}, bn: {} };
for (const file of fs.readdirSync(web).filter((name) => name.endsWith('.ts'))) {
  // A shop's own words for shared keys are their own table, below.
  if (file === 'seller-words.ts') continue;
  const text = fs.readFileSync(path.join(web, file), 'utf8');
  if (!/export const \w*(En|en)\b/.test(text) && file !== 'i18n.ts') continue;
  const module = await import(pathToFileURL(path.join(web, file)).href);
  for (const [name, value] of Object.entries(module)) {
    const lang = /(?:^e|E)n$/.test(name) ? 'en' : /(?:^b|B)n$/.test(name) ? 'bn' : null;
    if (lang && value && typeof value === 'object') Object.assign(words[lang], value);
  }
  if (file === 'i18n.ts') for (const lang of ['en', 'bn']) Object.assign(words[lang], module.dictionaries?.[lang] ?? module.strings?.[lang] ?? {});
}

const files = (dir) => fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => (entry.isDirectory() ? files(path.join(dir, entry.name)) : [path.join(dir, entry.name)]));
const have = new Set();
for (const file of files(path.join(lib, 'l10n'))) {
  if (file === target) continue;
  for (const [, key] of fs.readFileSync(file, 'utf8').matchAll(/^\s*'([\w.-]+)':/gm)) have.add(key);
}

/** What looks like a key and is none: permissions, saved settings, addresses. */
const OTHER = /^ecomsbd\.|\.(manage|money|write|book|export|view|com|be|jpg|dart)$/;

const used = new Set();
const missing = [];
const all = Object.keys(words.en);
const sources = [...files(path.join(lib, 'features', 'seller')), ...files(path.join(lib, 'data', 'seller')), path.join(lib, 'features', 'market_v2', 'creator_parts.dart'), path.join(lib, 'features', 'market_v2', 'sold_and_budget.dart')];
for (const file of sources) {
  const text = fs.readFileSync(file, 'utf8').replace(/^\s*(\/\/|import ).*$/gm, '');
  for (const [, literal] of text.matchAll(/'([a-z][a-zA-Z0-9]*\.(?:[\w.-]|\$\{[^}]*\}|\$\w+)+)'/g)) {
    if (!literal.includes('$')) {
      if (literal in words.en) used.add(literal);
      else if (!have.has(literal) && !literal.startsWith('sl.tab.') && !OTHER.test(literal)) missing.push([path.basename(file), literal]);
      continue;
    }
    const parts = literal.split(/\$\{[^}]*\}|\$\w+/).map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    const pattern = new RegExp(`^${parts.join('[\\w-]+')}$`);
    const found = all.filter((key) => pattern.test(key));
    if (!found.length && ![...have].some((key) => pattern.test(key)) && !literal.startsWith('sl.tab.') && !OTHER.test(literal)) missing.push([path.basename(file), literal]);
    for (const key of found) used.add(key);
  }
}

const rows = (lang) => [
  ...Object.entries(TABS).map(([tab, key]) => [`sl.tab.${tab}`, words[lang][key]]),
  ...[...used].filter((key) => !have.has(key)).sort((a, b) => all.indexOf(a) - all.indexOf(b)).map((key) => [key, words[lang][key]]),
];
const dart = (text) => {
  if (text === undefined) return "''";
  const plain = text.replaceAll('\\', '\\\\').replaceAll('$', '\\$').replaceAll('\n', '\\n');
  return plain.includes("'") && !plain.includes('"') ? `"${plain}"` : `'${plain.replaceAll("'", "\\'")}'`;
};
const table = (name, lang) => `const ${name} = <String, String>{\n${rows(lang).map(([key, text]) => `  '${key}': ${dart(text)},`).join('\n')}\n};\n`;
fs.writeFileSync(target, `/// The shop's words on the phone: the web's own, key for key. Written by\n/// \`tool/seller_strings.mjs\`; change a sentence on the web and run it again.\nlibrary;\n\n${table('sellerFinalEn', 'en')}\n${table('sellerFinalBn', 'bn')}`);
const shop = await import(pathToFileURL(path.join(web, 'seller-words.ts')).href);
/** Only what this app says itself; the web has keys the phone does not. */
const own = new Set([...have, ...used]);
const shopTable = (name, all) => `const ${name} = <String, String>{\n${Object.entries(all).filter(([key]) => own.has(key)).map(([key, text]) => `  '${key}': ${dart(text)},`).join('\n')}\n};\n`;
fs.appendFileSync(target, `\n/// What a shop reads where the Studio has its own word (D2): see \`seller-words.ts\` on the web.\n${shopTable('shopWordsEn', shop.sellerWordsEn)}\n${shopTable('shopWordsBn', shop.sellerWordsBn)}`);
const empty = rows('bn').filter(([, text]) => !text).concat(rows('en').filter(([, text]) => !text));
console.log(`${rows('en').length} keys written`);
for (const [file, key] of missing) console.log(`not on either side: ${file} ${key}`);
for (const [key] of empty) console.log(`no words: ${key}`);
if (missing.length || empty.length) process.exitCode = 1;
