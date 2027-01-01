'use client';

import Link from 'next/link';
import { useEffect, useRef, type ReactNode } from 'react';

import { Glyph } from '@/components/site/glyphs';
import { LEGAL } from '@/lib/legal-paths';
import { loginWords } from '@/lib/login-words';
import { useSession } from '@/lib/session';

import '@/components/site/fonts.css';
import s from './login.module.css';

/**
 * The page around login, sign-up, code and reset: the site's logo, language and type on the
 * left, one picture with what to expect on the right (not on a phone or a tablet).
 */

export interface Aside {
  picture: 'farah-large' | 'maya' | 'nabil';
  title: string;
  items: string[];
  foot: string;
  /** Steps carry numbers; a promise carries a tick. */
  numbered?: boolean;
  /** The line at the foot leads to support. */
  help?: boolean;
}

/** AVIF where the browser takes it, JPEG elsewhere; the words beside it say what matters. */
export function Picture({ name, width, height, className }: { name: string; width: number; height: number; className?: string }) {
  return (
    <picture>
      <source srcSet={`/site/${name}.avif`} type="image/avif" />
      {/* No image optimiser on this plan; the files have the size they are shown at. */}
      <img src={`/site/${name}.jpg`} alt="" width={width} height={height} loading="lazy" className={className} />
    </picture>
  );
}

/** A card of one's own beside the page: what others will see. */
export interface Preview {
  label: string;
  card: ReactNode;
}

export function Frame({ aside, foot, children }: { aside: Aside | Preview; foot?: ReactNode; children: ReactNode }) {
  const { locale, setLocale } = useSession();
  const t = loginWords[locale];
  const help = LEGAL.support[locale];
  return (
    <div className={s.page} lang={locale}>
      <div className={s.side}>
        <header className={s.top}>
          <a href={locale === 'bn' ? 'https://ecomsbd.com/bn' : 'https://ecomsbd.com/'} aria-label={t.home} className={s.brand}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/brand/logo-mark.v2.webp" alt="" width={36} height={36} />
            ecomsbd
          </a>
          <div role="group" aria-label={t.language} className={s.lang}>
            {(locale === 'bn' ? (['bn', 'en'] as const) : (['en', 'bn'] as const)).map((lang) => (
              <button key={lang} type="button" lang={lang} aria-pressed={lang === locale} onClick={() => setLocale(lang)}>
                {lang === 'bn' ? 'বাংলা' : 'EN'}
              </button>
            ))}
          </div>
        </header>
        <main className={s.main}>{children}</main>
        <footer className={s.foot}>
          <Link prefetch={false} href={help}>{t.foot.help}</Link>
          <Link prefetch={false} href={LEGAL.terms[locale]}>{t.foot.terms}</Link>
          <Link prefetch={false} href={LEGAL.privacy[locale]}>{t.foot.privacy}</Link>
          {foot ?? <Link prefetch={false} href={LEGAL.deletion[locale]}>{t.foot.deletion}</Link>}
        </footer>
      </div>
      {'card' in aside ? (
        <aside className={s.aside} aria-label={aside.label}>
          <div>
            <p className={s.label}>{aside.label}</p>
            {aside.card}
          </div>
        </aside>
      ) : (
        <Expect aside={aside} help={help} locale={locale} />
      )}
    </div>
  );
}

/** One picture and what to expect. */
function Expect({ aside, help, locale }: { aside: Aside; help: string; locale: 'en' | 'bn' }) {
  return (
    <aside className={s.aside} aria-label={aside.title}>
      <div>
        <Picture name={aside.picture} width={300} height={320} className={s.portrait} />
        <div className={s.card}>
          <h2>{aside.title}</h2>
          <ul>
            {aside.items.map((item, index) => (
              <li key={item}>
                <span className={s.mark} data-tick={aside.numbered ? undefined : ''}>
                  {aside.numbered ? new Intl.NumberFormat(locale === 'bn' ? 'bn-BD' : 'en').format(index + 1) : <Glyph name="check" size={16} />}
                </span>
                {item}
              </li>
            ))}
          </ul>
        </div>
        <p>{aside.help ? <Link prefetch={false} href={help}>{aside.foot}</Link> : aside.foot}</p>
      </div>
    </aside>
  );
}

/**
 * A step's heading. On a change of step it takes the focus, so a screen reader and the keyboard
 * go on from there; the first page a person opens keeps its own start.
 */
export function Title({ children, line, moved }: { children: ReactNode; line?: ReactNode; moved: boolean }) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (moved) heading.current?.focus();
  }, [moved]);
  return (
    <div>
      <h1 ref={heading} tabIndex={-1}>
        {children}
      </h1>
      {line ? <p className={s.line}>{line}</p> : null}
    </div>
  );
}
