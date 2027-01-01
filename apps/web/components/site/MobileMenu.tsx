import Link from 'next/link';

import { loginHref } from '@/lib/site-config';
import { LEGAL, type SiteLocale } from '@/lib/site-copy';
import { siteWords } from '@/lib/site-words';

import { Glyph } from './glyphs';
import { MemberLinks } from './Header';
import { Disclosure } from './interactive';
import { creatorSignup, sellerSignup } from './links';
import { OpenDeals } from './live';
import { LangSwitch, MENU, menuHref } from './nav';
import f from './frame.module.css';

/**
 * The phone menu: a full page under the bar. A native `<details>` (closes on Escape or a link);
 * the page behind it does not scroll while it is open (CSS `:has`).
 */
function Row({ href, title, line, here }: { href: string; title: string; line: string; here?: boolean }) {
  return (
    <Link prefetch={false} href={href} aria-current={here ? 'page' : undefined}>
      <span>
        <strong>{title}</strong>
        <span>{line}</span>
      </span>
      <Glyph name="next" size={20} />
    </Link>
  );
}

export function MobileMenu({ locale, path }: { locale: SiteLocale; path: string }) {
  const t = siteWords[locale].menu;
  return (
    <Disclosure
      className={f.phone}
      summaryClassName={f.toggle}
      label={t.menu}
      summary={
        <>
          <Glyph name="menu" size={22} className={f.iconMenu} />
          <Glyph name="close" size={22} className={f.iconClose} />
        </>
      }
    >
      <div className={f.sheet}>
        <nav className={f.rows} aria-label={t.menu}>
          <Row href={menuHref('sell', locale)} here={path === MENU.sell} {...t.phone.sell} />
          <Row href={menuHref('workstation', locale)} {...t.workstation} />
          <Row href={menuHref('earn', locale)} here={path === MENU.earn} {...t.phone.earn} />
          <OpenDeals>
            <Row href={menuHref('deals', locale)} here={path === MENU.deals} {...t.deals} />
          </OpenDeals>
          <Row href={menuHref('how', locale)} here={path === MENU.how} {...t.phone.how} />
          <Row href={menuHref('fees', locale)} here={path === MENU.fees} {...t.phone.fees} />
          <Row href={LEGAL.support[locale]} {...t.phone.support} />
        </nav>
        <div className={f.sheetLang}>
          <span>{t.language}</span>
          <LangSwitch locale={locale} path={path} />
        </div>
        <div className={f.sheetEnd}>
          <MemberLinks locale={locale} className={f.open!} />
          <a className={`${f.start} ${f.guest}`} href={sellerSignup(locale)} data-cta="seller" data-cta-pos="header">
            {t.sellerCta}
          </a>
          <a className={`${f.open} ${f.guest}`} href={creatorSignup(locale)} data-cta="creator" data-cta-pos="header">
            {t.creatorCta}
          </a>
          <a className={`${f.plain} ${f.guest}`} href={loginHref(locale)}>
            {t.login}
          </a>
        </div>
      </div>
    </Disclosure>
  );
}
