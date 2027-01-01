import { feeWords } from '@/lib/fee-words';
import { getSiteConfig, perRequest } from '@/lib/site-api';
import { signupHref, type SiteConfig } from '@/lib/site-config';
import type { SiteLocale } from '@/lib/site-copy';

import { FeeExamples, FeeMore, FeeOffers, FeePlans } from './FeeNumbers';
import { Glyph } from './glyphs';
import { sellerSignup } from './links';
import { FaqList, type FaqItem } from './prices';
import { SiteShell } from './SiteChrome';
import f from './fees.module.css';

/**
 * ecomsbd.com/fees and /bn/fees, after the final design (Fees, PhoneFees): what a month costs
 * on each plan at the amount the reader pays creators. Every number comes from the price book
 * (`usePrices()`); without one the page explains the rules and shows no numbers.
 */

export function feesFaq(locale: SiteLocale): FaqItem[] {
  const t = feeWords[locale].faq;
  return [{ ...t.creators, only: 'creatorFree' }, t.returns, t.when, t.vat, t.change, t.courier];
}

/** Everything between the header and the footer; the clock test draws it at any moment. */
export function FeesBody({ locale }: { locale: SiteLocale; config?: SiteConfig }) {
  const t = feeWords[locale];
  const start = sellerSignup(locale);
  return (
    <div className={f.page}>
      {/* A paid plan is chosen in the workstation, after the shop is there. */}
      <FeePlans t={t} links={{ free: start, paid: signupHref('seller', locale, '/workstation') }} />
      <FeeOffers t={t} />
      <FeeExamples t={t.examples} />
      <FeeMore t={t.more} />
      <section className={`${f.wrap} ${f.block} ${f.questions}`} aria-labelledby="fees-faq-title" id="fees-faq">
        <h2 id="fees-faq-title">{t.faq.title}</h2>
        <div>
          <FaqList items={feesFaq(locale)} icon={<Glyph name="plus" size={20} />} />
        </div>
      </section>
      <div className={f.startBar}>
        <a className={f.go} href={start} data-cta="seller" data-cta-pos="mobile_row">
          {t.start}
        </a>
      </div>
    </div>
  );
}

export async function FeesPage({ locale }: { locale: SiteLocale }) {
  await perRequest();
  const config = await getSiteConfig();
  return (
    <SiteShell locale={locale} config={config} path="/fees">
      <FeesBody locale={locale} />
    </SiteShell>
  );
}
