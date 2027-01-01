'use client';

import { createContext, useContext, useMemo, useSyncExternalStore, type ReactNode } from 'react';

import { feeSum, taka } from '@/lib/fees';
import { timelineValues } from '@/lib/money-timeline';
import { bookAt, factsNow, priceText, type PriceBook, type PriceFacts, type PriceValues } from '@/lib/site-price';

import { useLiveConfig } from './live';
import s from './site.module.css';

/**
 * Every price on a public page comes from this context (D1): the build's book until the live
 * config answers, then the live one, and in both the next version from its day on (D2). The
 * first render is the one in the HTML, so nothing is drawn twice while React starts.
 */

export type Locale = 'en' | 'bn';

export const PriceContext = createContext<{ locale: Locale; book: PriceBook }>({
  locale: 'en',
  book: { pricing: null, offers: [], next: null },
});

const MINUTE = 60_000;
const minuteNow = () => Math.floor(Date.now() / MINUTE) * MINUTE;

function everyMinute(listener: () => void) {
  const timer = window.setInterval(listener, 20_000);
  return () => window.clearInterval(timer);
}

export function PriceProvider({ locale, facts, at, children }: { locale: Locale; facts: PriceFacts; /** When the HTML was made. */ at: number; children: ReactNode }) {
  const live = useLiveConfig();
  const now = useSyncExternalStore(everyMinute, minuteNow, () => at);
  const value = useMemo(() => ({ locale, book: bookAt(factsNow(facts, live), now) }), [locale, facts, live, now]);
  return <PriceContext.Provider value={value}>{children}</PriceContext.Provider>;
}

export const usePrices = () => useContext(PriceContext);

/**
 * One sentence with prices in it: `{fee}`, `{creator}`, `{payout}`, and the days of a payment:
 * `{hold}`, `{day}`, `{due}`. With `deal` (paisa) it is an example: `{price}`, `{fee}` and
 * `{total}` are then the money of that deal.
 */
export function PriceText({ text, payout, values, deal }: { text: string; payout?: string; values?: PriceValues; deal?: number }) {
  const { locale, book } = usePrices();
  let all: PriceValues = { ...timelineValues(book.timeline, locale), ...values };
  if (deal !== undefined && book.pricing) {
    const sum = feeSum(deal, book.pricing.seller_fee_bps);
    all = { ...all, price: taka(deal, locale), fee: taka(sum.feePaisa, locale), total: taka(sum.totalPaisa, locale) };
  }
  return <>{priceText(text, payout, book.pricing, locale, all)}</>;
}

/** The advertised offers; an ended one drops out by itself. */
export function Offers({ title, until }: { title: string; until: string }) {
  const { locale, book } = usePrices();
  if (!book.offers.length) return null;
  return (
    <div data-testid="site-offers">
      <h3 className={s.h3} style={{ marginTop: 28 }}>
        {title}
      </h3>
      <ul className={s.feeNotes} style={{ marginTop: 12 }}>
        {book.offers.map((offer) => (
          <li key={offer.id}>
            <strong>{locale === 'bn' ? offer.name_bn : offer.name_en}</strong>
            <span>{locale === 'bn' ? offer.rule_bn : offer.rule_en}</span>
            <span>({until.replace('{date}', longDay(offer.ends_at, locale))})</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function longDay(iso: string, locale: Locale): string {
  return new Date(iso).toLocaleDateString(locale === 'bn' ? 'bn-BD' : 'en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'Asia/Dhaka' });
}

export interface FaqItem {
  q: string;
  /** The answer, with `{fee}`, `{creator}` or `{payout}` where a price belongs. */
  a: string;
  /** What it says instead while creators pay a fee when they withdraw. */
  payout?: string;
  values?: PriceValues;
  /** Shown only while this is true of the prices: no fee for creators, or any price at all. */
  only?: 'creatorFree' | 'priced';
  /** What it says once the money waits with us until the delivery (`escrow_live`). */
  escrow?: string;
  /** The homepage asks some questions for one reader only. */
  reader?: 'seller' | 'creator';
}

const shown = (item: FaqItem, book: PriceBook) =>
  !item.only || (item.only === 'creatorFree' ? book.pricing?.creator_fee_bps === 0 : book.pricing !== null);

/** The questions, and the same words as FAQPage data for search. */
export function FaqList({ items, icon }: { items: FaqItem[]; icon: ReactNode }) {
  const { locale, book } = usePrices();
  const escrow = useLiveConfig()?.money.escrow_live === true;
  const rows = items
    .filter((item) => shown(item, book))
    .map((item) => ({ q: item.q, reader: item.reader, a: priceText((escrow && item.escrow) || item.a, item.payout, book.pricing, locale, { ...timelineValues(book.timeline, locale), ...item.values }) }));
  return (
    <>
      {rows.map((row) => (
        <details className={s.faqItem} key={row.q} data-for={row.reader}>
          <summary>
            {row.q}
            {icon}
          </summary>
          <p>{row.a}</p>
        </details>
      ))}
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: JSON.stringify({
            '@context': 'https://schema.org',
            '@type': 'FAQPage',
            inLanguage: locale === 'bn' ? 'bn-BD' : 'en',
            mainEntity: rows.map((row) => ({ '@type': 'Question', name: row.q, acceptedAnswer: { '@type': 'Answer', text: row.a } })),
          }).replace(/</g, '\\u003c'),
        }}
      />
    </>
  );
}
