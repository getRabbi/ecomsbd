import Link from 'next/link';

import { sitePath, type SiteLocale } from '@/lib/site-copy';
import { siteWords } from '@/lib/site-words';

import f from './frame.module.css';

/** The pieces the menu bar, the phone menu and the footer share. */

/** Where the menu's lines lead. Each is a place with something to read, never an empty page (D5). */
export const MENU = {
  sell: '/sell',
  workstation: '/sell#business',
  hire: '/sell#stages',
  plan: '/fees#calculator',
  earn: '/earn',
  verified: '/earn#verified',
  deals: '/deals',
  how: '/how-it-works',
  fees: '/fees',
} as const;

/** `sitePath` for an address with a `#part`. */
export function menuHref(key: keyof typeof MENU, locale: SiteLocale): string {
  const [path, part] = MENU[key].split('#');
  return `${sitePath(path!, locale)}${part ? `#${part}` : ''}`;
}

export function Brand({ locale, size = 36 }: { locale: SiteLocale; size?: number }) {
  return (
    <Link prefetch={false} href={sitePath('/', locale)} className={f.brand}>
      {/* No image optimiser on this plan: a 96 px PNG. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src="/brand/logo-mark.v2.webp" alt="" width={size} height={size} />
      ecomsbd
    </Link>
  );
}

/** Two links, so the choice works without a script and search finds both languages. */
export function LangSwitch({ locale, path }: { locale: SiteLocale; path: string }) {
  const order = locale === 'bn' ? (['bn', 'en'] as const) : (['en', 'bn'] as const);
  return (
    <span className={f.lang} role="group" aria-label={siteWords[locale].menu.language}>
      {order.map((lang) => (
        <a key={lang} href={sitePath(path, lang)} hrefLang={lang} lang={lang} aria-current={lang === locale ? 'true' : undefined}>
          {lang === 'bn' ? 'বাংলা' : 'EN'}
        </a>
      ))}
    </span>
  );
}
