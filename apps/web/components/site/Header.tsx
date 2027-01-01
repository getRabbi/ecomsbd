import Link from 'next/link';
import type { ReactNode } from 'react';

import { appHref, loginHref, signupHref } from '@/lib/site-config';
import { sitePath, type SiteLocale } from '@/lib/site-copy';
import { siteWords } from '@/lib/site-words';

import { Glyph } from './glyphs';
import { Disclosure } from './interactive';
import { creatorSignup, sellerSignup } from './links';
import { OpenDeals, WhenLive } from './live';
import { MobileMenu } from './MobileMenu';
import { Brand, LangSwitch, MENU, menuHref } from './nav';
import f from './frame.module.css';

/**
 * The menu bar (D4 to D8): white and solid on every page. Two small menus open on a click and
 * close on Escape, a click outside or a link. A visitor who is logged in to the app sees the
 * way to their shop or studio instead of "Log in" (`data-member`, set before the first paint).
 * Up to 1080 px wide "Log in" and the menu button stay; the rest is the phone menu.
 */

function Line({ href, title, children }: { href: string; title: string; children: ReactNode }) {
  return (
    <Link prefetch={false} href={href} className={f.item}>
      <strong>{title}</strong>
      <span>{children}</span>
    </Link>
  );
}

/** "Start free" opens the sign-up of the page's reader; a page for both asks who it is (D21). */
export function startHref(path: string, locale: SiteLocale): { href: string; role?: 'seller' | 'creator' } {
  if (path === '/earn') return { href: creatorSignup(locale), role: 'creator' };
  if (path === '/sell' || path === '/fees') return { href: sellerSignup(locale), role: 'seller' };
  return { href: signupHref(null, locale) };
}

/** Both buttons are in the HTML; the page's `data-member` shows one of them or none. */
export function MemberLinks({ locale, className }: { locale: SiteLocale; className: string }) {
  const t = siteWords[locale].menu;
  return (
    <>
      <a className={`${className} ${f.memberSeller}`} href={appHref('/home', locale)}>
        {t.openShop}
      </a>
      <a className={`${className} ${f.memberCreator}`} href={appHref('/studio', locale)}>
        {t.openStudio}
      </a>
    </>
  );
}

export function Header({ locale, path }: { locale: SiteLocale; path: string }) {
  const t = siteWords[locale].menu;
  const start = startHref(path, locale);
  const here = (...paths: string[]) => (paths.includes(path) ? '' : undefined);
  const caret = <Glyph name="caret" size={16} className={f.caret} />;
  return (
    <header className={f.bar} data-site-header="">
      <div className={f.row}>
        <Brand locale={locale} />
        <nav className={f.nav} aria-label={t.label}>
          <Disclosure name="site-menu" className={f.menu} summaryClassName={f.link} summaryHere={here('/sell')} summary={<>{t.sellers}{caret}</>}>
            <div className={`${f.panel} ${f.wide}`}>
              <Line href={menuHref('sell', locale)} title={t.sell.title}>{t.sell.line}</Line>
              <Line href={menuHref('workstation', locale)} title={t.workstation.title}>{t.workstation.line}</Line>
              <Line href={menuHref('hire', locale)} title={t.hire.title}>
                <WhenLive feature="paid_work" live={t.hire.line} until={t.hire.soon} />
              </Line>
              <Line href={menuHref('plan', locale)} title={t.plan.title}>{t.plan.line}</Line>
            </div>
          </Disclosure>
          <Disclosure name="site-menu" className={f.menu} summaryClassName={f.link} summaryHere={here('/earn', '/deals', '/explore')} summary={<>{t.creators}{caret}</>}>
            <div className={f.panel}>
              <Line href={menuHref('earn', locale)} title={t.earn.title}>{t.earn.line}</Line>
              <Line href={menuHref('verified', locale)} title={t.verified.title}>{t.verified.line}</Line>
              <OpenDeals>
                <Line href={menuHref('deals', locale)} title={t.deals.title}>{t.deals.line}</Line>
              </OpenDeals>
            </div>
          </Disclosure>
          <Link prefetch={false} className={f.link} href={menuHref('how', locale)} aria-current={path === MENU.how ? 'page' : undefined}>
            {t.how}
          </Link>
          <Link prefetch={false} className={f.link} href={sitePath(MENU.fees, locale)} aria-current={path === MENU.fees ? 'page' : undefined}>
            {t.fees}
          </Link>
        </nav>
        <div className={f.end}>
          <LangSwitch locale={locale} path={path} />
          <a className={`${f.link} ${f.login} ${f.guest}`} href={loginHref(locale)}>
            {t.login}
          </a>
          <a className={`${f.start} ${f.guest}`} href={start.href} data-cta={start.role} data-cta-pos={start.role ? 'header' : undefined}>
            {t.start}
          </a>
          <MemberLinks locale={locale} className={f.open!} />
          <MobileMenu locale={locale} path={path} />
        </div>
      </div>
    </header>
  );
}
