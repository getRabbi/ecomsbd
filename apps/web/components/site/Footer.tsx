import Link from 'next/link';

import { EpsStrip } from '@/components/fees/EpsStrip';
import { onlineCopy } from '@/lib/online-pay';
import { loginHref, type SiteConfig } from '@/lib/site-config';
import { LEGAL, PLAY_URL, siteCopy, sitePath, type SiteLocale } from '@/lib/site-copy';

import { STATIC_SITE } from '@/lib/site-static';

import { LiveEps } from './live';
import { Brand, LangSwitch, navItems } from './nav';
import s from './site.module.css';

/**
 * WP-S2: the site footer — product links, the legal pages that exist today,
 * support, the language switch and "© ecomsbd · Made in Bangladesh".
 */
export function Footer({ locale, config, path }: { locale: SiteLocale; config: SiteConfig; path: string }) {
  const t = siteCopy[locale];
  return (
    <footer className={s.footer} data-dark="">
      <div className={`${s.wrap} ${s.footGrid}`}>
        <div className={s.footBrand}>
          <Brand locale={locale} />
          <LangSwitch locale={locale} path={path} />
        </div>
        <nav aria-labelledby="foot-product">
          <h2 id="foot-product">{t.footer.product}</h2>
          <ul>
            {navItems(locale, config).map((item) => (
              <li key={item.href}>
                <Link prefetch={false} href={sitePath(item.href, locale)}>
                  {item.label}
                </Link>
              </li>
            ))}
            <li>
              <a href={PLAY_URL}>{t.footer.android}</a>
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
        <span>© ecomsbd · {t.footer.madeIn}</span>
      </div>
      <div className={s.wrap}>
        {STATIC_SITE ? <LiveEps label={onlineCopy[locale].strip} /> : null}
        {!STATIC_SITE && config.money.online_payments ? <EpsStrip dark label={onlineCopy[locale].strip} className={s.footPay} /> : null}
      </div>
    </footer>
  );
}
