import Link from 'next/link';
import type { ReactNode } from 'react';
import { preload } from 'react-dom';

import { loginHref, signupHref, sitePageCode, type SiteConfig } from '@/lib/site-config';
import { LEGAL, PLAY_URL, siteCopy, sitePath, type SiteLocale } from '@/lib/site-copy';

import { SiteBeacon } from './beacon';
import { Glyph } from './glyphs';
import { Disclosure } from './interactive';
import s from './site.module.css';
import './fonts.css';

/**
 * WP-S1: the frame every public page shares — header, footer, language switch
 * and the role menu. Server-rendered; the only script is the menu's close
 * behaviour. `path` is the page's English path, so the switch lands on the
 * same page in the other language.
 */

/** Where each role lands after sign-up: Seller Home, or the creator Studio. */
export const SELLER_SIGNUP = signupHref('seller', '/home');
export const CREATOR_SIGNUP = signupHref('creator', '/studio');

function preloadFonts(locale: SiteLocale) {
  // The headline and body faces of this language; the rest load on demand.
  const files =
    locale === 'bn'
      ? ['/fonts/noto-sans-bengali-700.v1.woff2', '/fonts/noto-sans-bengali-400.v1.woff2']
      : ['/fonts/reddit-sans-800.v1.woff2', '/fonts/reddit-sans-400.v1.woff2'];
  for (const href of files) preload(href, { as: 'font', type: 'font/woff2', crossOrigin: 'anonymous' });
}

function Brand({ locale }: { locale: SiteLocale }) {
  return (
    <Link prefetch={false} href={sitePath('/', locale)} className={s.brand}>
      {/* A 96 px PNG shown at 28 px; no image optimiser on this plan. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src="/brand/logo-mark.png" alt="" width={28} height={28} className={s.brandMark} />
      ecomsbd
    </Link>
  );
}

function LangSwitch({ locale, path }: { locale: SiteLocale; path: string }) {
  const t = siteCopy[locale].nav;
  return (
    <span className={s.lang}>
      <a href={sitePath(path, 'bn')} hrefLang="bn" lang="bn" aria-current={locale === 'bn'} aria-label={locale === 'en' ? t.switchToLabel : undefined}>
        বাংলা
      </a>
      <a href={sitePath(path, 'en')} hrefLang="en" lang="en" aria-current={locale === 'en'} aria-label={locale === 'bn' ? t.switchToLabel : undefined}>
        EN
      </a>
    </span>
  );
}

function navItems(locale: SiteLocale, config: SiteConfig) {
  const t = siteCopy[locale].nav;
  return [
    { href: '/sell', label: t.sellers },
    { href: '/earn', label: t.creators },
    // The public network's pages answer only while it is on.
    ...(config.market.public
      ? [
          { href: '/deals', label: t.deals },
          { href: '/explore', label: t.explore },
        ]
      : []),
    { href: '/fees', label: t.fees },
  ];
}

export function SiteHeader({ locale, config, path }: { locale: SiteLocale; config: SiteConfig; path: string }) {
  const t = siteCopy[locale].nav;
  const items = navItems(locale, config);
  return (
    <header className={s.header}>
      <div className={`${s.wrap} ${s.headerRow}`}>
        <Brand locale={locale} />
        <nav className={s.nav} aria-label={t.label}>
          {items.map((item) => (
            <Link
              prefetch={false}
              key={item.href}
              href={sitePath(item.href, locale)}
              aria-current={item.href === path ? 'page' : undefined}
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <div className={s.headerEnd}>
          <LangSwitch locale={locale} path={path} />
          <a className={s.login} href={loginHref}>
            {t.login}
          </a>
          <Disclosure
            className={s.menu}
            summaryClassName={`${s.btn} ${s.menuButton}`}
            summary={
              <>
                {t.getStarted}
                <Glyph name="caret" size={18} className={s.caret} />
              </>
            }
          >
            <div className={s.menuPanel}>
              <a className={s.menuItem} href={SELLER_SIGNUP} data-cta="seller">
                <span className={s.menuIcon}>
                  <Glyph name="store" />
                </span>
                <strong>{t.imSeller}</strong>
                <span>{t.imSellerHint}</span>
              </a>
              <a className={s.menuItem} href={CREATOR_SIGNUP} data-cta="creator">
                <span className={s.menuIcon}>
                  <Glyph name="play" />
                </span>
                <strong>{t.imCreator}</strong>
                <span>{t.imCreatorHint}</span>
              </a>
            </div>
          </Disclosure>
          <Disclosure
            className={s.mobileNav}
            summaryClassName={s.mobileToggle}
            label={t.menu}
            summary={<Glyph name="menu" size={22} />}
          >
            <nav className={s.mobilePanel} aria-label={t.label}>
              {items.map((item) => (
                <Link prefetch={false} key={item.href} href={sitePath(item.href, locale)}>
                  {item.label}
                </Link>
              ))}
              <a href={loginHref}>{t.login}</a>
              <LangSwitch locale={locale} path={path} />
            </nav>
          </Disclosure>
        </div>
      </div>
    </header>
  );
}

export function SiteFooter({ locale, config, path }: { locale: SiteLocale; config: SiteConfig; path: string }) {
  const t = siteCopy[locale];
  const items = navItems(locale, config);
  return (
    <footer className={s.footer}>
      <div className={`${s.wrap} ${s.footGrid}`}>
        <div className={s.footBrand}>
          <Brand locale={locale} />
          <p>{t.footer.tagline}</p>
          <p>{t.footer.noTrackers}</p>
          <LangSwitch locale={locale} path={path} />
        </div>
        <nav aria-labelledby="foot-product">
          <h2 id="foot-product">{t.footer.product}</h2>
          <ul>
            {items.map((item) => (
              <li key={item.href}>
                <Link prefetch={false} href={sitePath(item.href, locale)}>
                  {item.label}
                </Link>
              </li>
            ))}
            <li>
              <Link prefetch={false} href={sitePath('/how-it-works', locale)}>
                {t.nav.howItWorks}
              </Link>
            </li>
          </ul>
        </nav>
        <nav aria-labelledby="foot-help">
          <h2 id="foot-help">{t.footer.help}</h2>
          <ul>
            <li>
              <Link prefetch={false} href={LEGAL.support[locale]}>
                {t.footer.support}
              </Link>
            </li>
            <li>
              <a href={PLAY_URL}>{t.footer.android}</a>
            </li>
            <li>
              <a href={loginHref}>{t.nav.login}</a>
            </li>
          </ul>
        </nav>
        <nav aria-labelledby="foot-legal">
          <h2 id="foot-legal">{t.footer.legal}</h2>
          <ul>
            <li>
              <Link prefetch={false} href={LEGAL.terms[locale]}>
                {t.footer.terms}
              </Link>
            </li>
            <li>
              <Link prefetch={false} href={LEGAL.privacy[locale]}>
                {t.footer.privacy}
              </Link>
            </li>
            <li>
              <Link prefetch={false} href={LEGAL.deletion[locale]}>
                {t.footer.deletion}
              </Link>
            </li>
          </ul>
        </nav>
      </div>
      <div className={`${s.wrap} ${s.footBottom}`}>
        <span>
          © {new Date().getFullYear()} ecomsbd. {t.footer.rights}
        </span>
      </div>
    </footer>
  );
}

export function SiteShell({
  locale,
  config,
  path,
  children,
}: {
  locale: SiteLocale;
  config: SiteConfig;
  path: string;
  children: ReactNode;
}) {
  preloadFonts(locale);
  return (
    <div className={s.site} lang={locale}>
      <a className={s.skip} href="#main">
        {siteCopy[locale].common.skip}
      </a>
      <SiteHeader locale={locale} config={config} path={path} />
      <main id="main">{children}</main>
      <SiteFooter locale={locale} config={config} path={path} />
      <SiteBeacon page={sitePageCode(path)} locale={locale} />
    </div>
  );
}
