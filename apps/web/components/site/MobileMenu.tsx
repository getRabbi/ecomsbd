import Link from 'next/link';

import { loginHref, type SiteConfig } from '@/lib/site-config';
import { siteCopy, sitePath, type SiteLocale } from '@/lib/site-copy';

import { creatorCta } from './Door';
import { Glyph } from './glyphs';
import { Disclosure } from './interactive';
import { CREATOR_SIGNUP, SELLER_SIGNUP } from './links';
import { LangSwitch } from './nav';
import s from './site.module.css';

/**
 * WP-S2: the phone and tablet menu — a button that opens a full-height sheet
 * under the header with the page links, both role buttons, language and
 * Log in. A native `<details>` (closes on Escape, an outside tap or a link);
 * the page behind it does not scroll while it is open (CSS `:has`).
 */
export function MobileMenu({
  locale,
  config,
  path,
  items,
}: {
  locale: SiteLocale;
  config: SiteConfig;
  path: string;
  items: { href: string; label: string }[];
}) {
  const t = siteCopy[locale].nav;
  return (
    <Disclosure
      className={s.mobileNav}
      summaryClassName={s.mobileToggle}
      label={t.menu}
      summary={
        <>
          <Glyph name="menu" size={22} className={s.iconMenu} />
          <Glyph name="close" size={22} className={s.iconClose} />
        </>
      }
    >
      <div className={s.sheet}>
        <nav className={s.sheetNav} aria-label={t.label}>
          {items.map((item) => (
            <Link
              prefetch={false}
              key={item.href}
              href={sitePath(item.href, locale)}
              aria-current={item.href === path ? 'page' : undefined}
            >
              {item.label}
              <Glyph name="arrow" size={18} />
            </Link>
          ))}
        </nav>
        <div className={s.sheetCtas}>
          <a className={s.btn} href={SELLER_SIGNUP} data-cta="seller" data-cta-pos="header">
            <Glyph name="store" size={20} />
            {siteCopy[locale].hero.seller.cta}
          </a>
          <a className={s.btnDark} href={CREATOR_SIGNUP} data-cta="creator" data-cta-pos="header">
            <Glyph name="play" size={20} />
            {creatorCta(locale, config)}
          </a>
        </div>
        <div className={s.sheetFoot}>
          <LangSwitch locale={locale} path={path} />
          <a className={s.login} href={loginHref}>
            {t.login}
          </a>
        </div>
      </div>
    </Disclosure>
  );
}
