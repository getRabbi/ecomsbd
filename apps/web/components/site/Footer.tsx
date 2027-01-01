import Link from 'next/link';

import { onlineCopy } from '@/lib/online-pay';
import { loginHref, type SiteConfig } from '@/lib/site-config';
import { LEGAL, PLAY_URL, type SiteLocale } from '@/lib/site-copy';
import { renderedAt } from '@/lib/site-static';
import { siteWords } from '@/lib/site-words';

import { creatorSignup } from './links';
import { LiveEps, WhenOnline } from './live';
import { Brand, menuHref } from './nav';
import f from './frame.module.css';

/** The footer of every public page: where each reader goes, help, the legal pages, how shops pay. */
export function Footer({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const { menu, footer: t } = siteWords[locale];
  const online = config.money.online_payments;
  const page = (href: string, label: string) => (
    <li>
      <Link prefetch={false} href={href}>
        {label}
      </Link>
    </li>
  );
  const column = (id: string, title: string, links: React.ReactNode) => (
    <nav aria-labelledby={`foot-${id}`}>
      <h2 id={`foot-${id}`}>{title}</h2>
      <ul>{links}</ul>
    </nav>
  );
  return (
    <footer className={f.footer}>
      <div className={f.footIn}>
        <div className={f.footGrid}>
          <div className={f.footBrand}>
            <Brand locale={locale} />
            <p>{t.line}</p>
          </div>
          {column(
            'sellers',
            t.sellers,
            <>
              {page(menuHref('sell', locale), menu.sell.title)}
              {page(menuHref('workstation', locale), menu.workstation.title)}
              {page(menuHref('fees', locale), t.feesAndPlans)}
            </>,
          )}
          {column(
            'creators',
            t.creators,
            <>
              {page(menuHref('earn', locale), menu.earn.title)}
              {page(menuHref('verified', locale), menu.verified.title)}
              <li>
                <a href={creatorSignup(locale)}>{t.join}</a>
              </li>
            </>,
          )}
          {column(
            'help',
            t.help,
            <>
              {page(LEGAL.support[locale], t.support)}
              <li>
                <a href={loginHref(locale)}>{menu.login}</a>
              </li>
              <li>
                <a href={PLAY_URL}>{t.android}</a>
              </li>
            </>,
          )}
          {column(
            'legal',
            t.legal,
            <>
              {page(LEGAL.terms[locale], t.terms)}
              {page(LEGAL.privacy[locale], t.privacy)}
              {page(LEGAL.deletion[locale], t.deletion)}
            </>,
          )}
        </div>
        <p className={f.footEnd}>
          <span>© {new Date(renderedAt()).getUTCFullYear()} ecomsbd</span>
          <WhenOnline initial={online}>{t.eps}</WhenOnline>
        </p>
        <LiveEps label={onlineCopy[locale].strip} initial={online} />
      </div>
    </footer>
  );
}
