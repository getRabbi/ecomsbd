import Link from 'next/link';

import { marketLive, type SiteConfig } from '@/lib/site-config';
import { siteCopy, sitePath, type SiteLocale } from '@/lib/site-copy';

import s from './site.module.css';

/** WP-S2: the pieces the header, the menu sheet and the footer share. */

export function navItems(locale: SiteLocale, config: SiteConfig): { href: string; label: string }[] {
  const t = siteCopy[locale].nav;
  return [
    { href: '/sell', label: t.sellers },
    { href: '/earn', label: t.creators },
    { href: '/how-it-works', label: t.howItWorks },
    { href: '/fees', label: t.fees },
    ...(marketLive(config)
      ? [
          { href: '/deals', label: t.deals },
          { href: '/explore', label: t.explore },
        ]
      : []),
  ];
}

export function Brand({ locale }: { locale: SiteLocale }) {
  return (
    <Link prefetch={false} href={sitePath('/', locale)} className={s.brand}>
      {/* A 96 px PNG shown at 28 px; no image optimiser on this plan. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src="/brand/logo-mark.png" alt="" width={28} height={28} className={s.brandMark} />
      ecomsbd
    </Link>
  );
}

export function LangSwitch({ locale, path }: { locale: SiteLocale; path: string }) {
  const t = siteCopy[locale].nav;
  return (
    <span className={s.lang}>
      <a
        href={sitePath(path, 'bn')}
        hrefLang="bn"
        lang="bn"
        aria-current={locale === 'bn'}
        aria-label={locale === 'en' ? t.switchToLabel : undefined}
      >
        বাংলা
      </a>
      <a
        href={sitePath(path, 'en')}
        hrefLang="en"
        lang="en"
        aria-current={locale === 'en'}
        aria-label={locale === 'bn' ? t.switchToLabel : undefined}
      >
        EN
      </a>
    </span>
  );
}
