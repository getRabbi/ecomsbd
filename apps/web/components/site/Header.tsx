import Link from 'next/link';

import { loginHref, type SiteConfig } from '@/lib/site-config';
import { siteCopy, sitePath, type SiteLocale } from '@/lib/site-copy';

import { Glyph } from './glyphs';
import { Disclosure } from './interactive';
import { CREATOR_SIGNUP, SELLER_SIGNUP } from './links';
import { MobileMenu } from './MobileMenu';
import { Brand, LangSwitch, navItems } from './nav';
import s from './site.module.css';

/**
 * WP-S2: the sticky site header (64 px, 56 once the page scrolls, in CSS).
 * Links: For sellers · For creators · How it works · Fees, and Deals and
 * Explore only while the public market is live. Right: language, Log in, and
 * "Get started" with a choice of role. Under 1080 px everything moves into
 * the full-height menu sheet.
 */

export function Header({ locale, config, path }: { locale: SiteLocale; config: SiteConfig; path: string }) {
  const t = siteCopy[locale].nav;
  const items = navItems(locale, config);
  return (
    <header className={s.header} data-site-header="">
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
            summaryClassName={`${s.btn} ${s.btnSm}`}
            summary={
              <>
                {t.getStarted}
                <Glyph name="caret" size={18} className={s.caret} />
              </>
            }
          >
            <div className={s.menuPanel}>
              <a className={s.menuItem} href={SELLER_SIGNUP} data-cta="seller" data-cta-pos="header">
                <span className={s.menuIcon}>
                  <Glyph name="store" />
                </span>
                <strong>{t.imSeller}</strong>
                <span>{t.imSellerHint}</span>
              </a>
              <a className={s.menuItem} href={CREATOR_SIGNUP} data-cta="creator" data-cta-pos="header">
                <span className={s.menuIcon}>
                  <Glyph name="play" />
                </span>
                <strong>{t.imCreator}</strong>
                <span>{t.imCreatorHint}</span>
              </a>
            </div>
          </Disclosure>
          <MobileMenu locale={locale} config={config} path={path} items={items} />
        </div>
      </div>
    </header>
  );
}
