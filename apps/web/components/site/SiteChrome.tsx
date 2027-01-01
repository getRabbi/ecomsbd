import type { ReactNode } from 'react';
import { preload } from 'react-dom';

import { sitePageCode, type SiteConfig } from '@/lib/site-config';
import { siteCopy, type SiteLocale } from '@/lib/site-copy';
import { priceFacts } from '@/lib/site-price';
import { renderedAt } from '@/lib/site-static';

import { SiteBeacon } from './beacon';
import { Footer } from './Footer';
import { Header } from './Header';
import { MEMBER_BOOT, Motion } from './Motion';
import { PriceProvider } from './prices';
import s from './site.module.css';
import './fonts.css';

/**
 * WP-S1/S2: the frame every public page shares — header, footer, language
 * switch and the role menu. Server-rendered; the only scripts are the menus'
 * close behaviour, the funnel beacon and the off-screen pause for loops.
 * `path` is the page's English path, so the switch lands on the same page in
 * the other language.
 */

/**
 * The hero's faces, Latin and Bengali (WP-S2): the headline weight and the
 * body weight of the page's language, and the Latin body face a Bangla page
 * still uses for "ecomsbd", the codes and the headline's spaces. The rest load on demand.
 */
function preloadFonts(locale: SiteLocale) {
  const files =
    locale === 'bn'
      ? [
          '/fonts/noto-sans-bengali-700.v1.woff2',
          '/fonts/noto-sans-bengali-400.v1.woff2',
          '/fonts/reddit-sans-400.v1.woff2',
          // S4: the Bangla headline's spaces and punctuation are Reddit Sans 800;
          // without it the h1 painted again at ~1.5 s (LCP 3.2 s on mobile).
          '/fonts/reddit-sans-800.v1.woff2',
        ]
      : ['/fonts/reddit-sans-800.v1.woff2', '/fonts/reddit-sans-400.v1.woff2', '/fonts/reddit-sans-600.v1.woff2'];
  for (const href of files) preload(href, { as: 'font', type: 'font/woff2', crossOrigin: 'anonymous' });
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
    <div className={s.site} lang={locale} data-site="" suppressHydrationWarning>
      <script dangerouslySetInnerHTML={{ __html: MEMBER_BOOT }} />
      <a className={s.skip} href="#main">
        {siteCopy[locale].common.skip}
      </a>
      <Header locale={locale} path={path} />
      <main id="main">
        <PriceProvider locale={locale} facts={priceFacts(config)} at={renderedAt()}>
          {children}
        </PriceProvider>
      </main>
      <Footer locale={locale} config={config} />
      <SiteBeacon page={sitePageCode(path)} locale={locale} />
      <Motion />
    </div>
  );
}
