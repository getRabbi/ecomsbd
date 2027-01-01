'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';

import { DealOffers, PlanSaving } from '@/components/fees/FeeBreakdown';
import { useFormatLabel } from '@/components/market-v2/CreatorCardV2';
import { Holding, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { api, ApiError } from '@/lib/api';
import type { RatePackage } from '@/lib/channel';
import { featureOpen } from '@/lib/features';
import { offerName, pct, type FeeLocale } from '@/lib/fees';
import { FILE_FORMATS } from '@/lib/hire-deliver';
import { addDays, dhakaToday, type HireView, type QuoteView } from '@/lib/hire-work';
import type { StringKey } from '@/lib/i18n';
import type { ListingView } from '@/lib/market';
import { fairMark, firstName, packagePrice, platformLabel, type PackagePrice, type PriceRange } from '@/lib/market-v2';
import { missingIn, offerBody, type Offer } from '@/lib/seller-offer';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

const ADVANCES = [0, 2_500, 5_000] as const;

/** "2 changes, ready in 4 days", and how a package paid by views or clicks counts. */
function usePackageLine(): (pack: RatePackage, price: PackagePrice) => string {
  const { t, money } = useSums();
  return (pack, price) =>
    [
      platformLabel(pack.platform),
      price.basis === 'DELIVERY' ? t('mv.p.onDelivery') : '',
      price.basis === 'VIEWS' && price.capPaisa ? t('mv.p.upTo', { price: money(price.capPaisa) }) : '',
      price.basis === 'CLICKS' && price.capPaisa ? t('mv.p.upToClicks', { price: money(price.capPaisa) }) : '',
      typeof pack.terms.base_paisa === 'number' && pack.terms.base_paisa > 0 ? t('mv.p.plusBase', { price: money(pack.terms.base_paisa) }) : '',
      pack.revisions ? t('mv.changes', { n: pack.revisions }) : '',
      t('s.offer.ready', { n: pack.delivery_days }),
      price.plusCommission && price.basis !== 'DELIVERY' ? t('mv.p.plusCommission') : '',
    ]
      .filter(Boolean)
      .join(', ');
}

/**
 * Hire one creator (D8, D11): the package, the product, the words, what is paid before they
 * start, and every sum from the quote API. What is sent is what is shown: when the price
 * changed meanwhile the API sends nothing and the new sum is shown here.
 */
export function HireOffer({
  handle,
  name,
  niche,
  packages,
  start,
  onSell,
}: {
  handle: string;
  name: string;
  niche: string | undefined;
  packages: RatePackage[];
  start: { packageId: string | null; rush: boolean };
  /** "Or let them sell for commission". */
  onSell: () => void;
}) {
  const { t, locale, money, count, num, dayMonth } = useSums();
  const { me, can } = useShop();
  const formatLabel = useFormatLabel();
  const line = usePackageLine();
  const first = firstName(name);
  const box = useRef<HTMLElement | null>(null);
  const [offer, setOffer] = useState<Offer>({ packageId: start.packageId ?? packages[0]?.id ?? '', rush: start.rush, listingId: '', words: '', draftDue: '', advanceBps: 0, consent: false });
  const [quoted, setQuoted] = useState<{ key: string; quote: QuoteView | null; error: unknown } | null>(null);
  /** Counts up when a code, a proved phone or the API itself changed the price. */
  const [again, setAgain] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<'changed' | 'product' | 'consent' | null>(null);
  const [sent, setSent] = useState<HireView | null>(null);
  const set = (changes: Partial<Offer>) => setOffer((all) => ({ ...all, ...changes }));

  const pack = packages.find((one) => one.id === offer.packageId) ?? packages[0]!;
  const price = packagePrice(pack.terms);
  const total = price.basis === 'TOTAL';
  const rushDays = pack.extras.rush_days;
  const rush = offer.rush && Boolean(rushDays);
  const days = rush && rushDays ? rushDays : pack.delivery_days;
  // Commission counts orders of one product: without one there is nothing to count.
  const needsProduct = price.plusCommission;
  const products = useApi<{ items: ListingView[] }>(featureOpen(me, 'deals') && can('market.view') ? '/market/listings' : null, { status: 'ACTIVE' });
  const key = `${handle}|${pack.id}|${rush}|${again}`;
  useEffect(() => {
    let live = true;
    api
      .post<QuoteView>('/hires/quote', { creator_handle: handle, package_id: pack.id, rush })
      .then((quote) => live && setQuoted({ key, quote, error: null }))
      .catch((caught: unknown) => live && setQuoted({ key, quote: null, error: caught }));
    return () => {
      live = false;
    };
  }, [handle, pack.id, rush, key]);
  // The answer of the package before this one is not this one's price.
  const quote = quoted?.key === key ? quoted.quote : null;
  const range = useApi<PriceRange>(total ? '/creators/price-range' : null, {
    format: pack.format,
    handle: pack.platform ? handle : undefined,
    platform: pack.platform ?? undefined,
    niche: pack.platform ? undefined : niche,
  });
  const fair = total && price.paisa ? fairMark(price.paisa, range.data) : null;

  async function send() {
    const missing = missingIn({ ...offer, rush }, quote, needsProduct);
    if (missing) {
      if (missing === 'price') return;
      setNotice(missing);
      const field = box.current?.querySelector<HTMLElement>(`[name="offer-${missing}"]`);
      field?.scrollIntoView({ block: 'center' });
      field?.focus();
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      setSent(await api.post<HireView>('/hires', offerBody(handle, { ...offer, packageId: pack.id, rush }, quote!, days)));
    } catch (caught) {
      if (caught instanceof ApiError && caught.details?.reason === 'quote_changed') {
        setNotice('changed');
        setAgain((n) => n + 1);
      } else setError(caught);
    } finally {
      setBusy(false);
    }
  }

  if (sent) return <Sent name={first} hours={quote?.accept_hours} respondBy={sent.respond_by} id={sent.id} />;

  const direct = quote?.protection === 'DIRECT_UNPROTECTED';
  // As the API counts it; the most it takes is half.
  const part = (bps: number) => Math.floor(((quote?.funding_paisa ?? 0) * bps) / 10_000);
  const advance = direct && quote.max_advance_paisa > 0 ? part(offer.advanceBps) : 0;
  const files = FILE_FORMATS.includes(pack.format);
  const nothingNow = price.basis === 'DELIVERY';
  const due = offer.draftDue || addDays(dhakaToday(), days);
  const steps: [string, string][] = quote
    ? [
        [
          t('s.offer.yes', { name: first }),
          quote.protection === 'ESCROW' && quote.total_paisa ? t('s.offer.held', { sum: money(quote.total_paisa) }) : advance ? t('s.offer.advance', { sum: money(advance), name: first }) : t('s.offer.starts', { name: first }),
        ],
        [dayMonth(due), `${t('s.offer.draft', { n: count(quote.review_hours ?? 72) })}${pack.revisions ? ` ${t('s.offer.free', { n: pack.revisions })}` : ''}`],
        [t('s.offer.approve'), t(files ? 's.offer.files' : 's.offer.posts', { name: first })],
        [
          t('s.offer.after'),
          nothingNow
            ? t('mv.p.onDelivery')
            : quote.protection === 'ESCROW'
              ? t('s.offer.partnerPays', { name: first })
              : t(total ? 's.offer.rest' : 's.offer.restMost', { sum: money(quote.funding_paisa - advance), name: first }),
        ],
      ]
    : [];
  const sum = quote ? money(quote.total_paisa) : '';

  return (
    <section ref={box} className="sf-card sl-offer" aria-label={t('s.offer.title', { name: first })} data-testid="hire-panel" data-hiring>
      <h2>{t('s.offer.title', { name: first })}</h2>
      <fieldset className="sl-packs">
        <legend>{t('s.offer.what', { name: first })}</legend>
        {packages.map((one) => {
          const cost = packagePrice(one.terms);
          const on = one.id === pack.id;
          return (
            <label key={one.id} className="sl-pack" data-on={on || undefined}>
              <input type="radio" name="offer-package" checked={on} onChange={() => set({ packageId: one.id, rush: false })} />
              <span>
                <b>{one.title ?? formatLabel(one.format)}</b>
                <small>{line(one, cost)}</small>
              </span>
              <span className="sl-pack__price">
                <b>{cost.paisa === null ? t('mv.p.commission') : money(cost.paisa)}</b>
                {cost.basis === 'TOTAL' ? null : <small>{t(cost.basis === 'VIEWS' ? 'mv.p.per1000' : cost.basis === 'CLICKS' ? 'mv.p.perClick' : 'mv.p.perDelivery')}</small>}
              </span>
            </label>
          );
        })}
      </fieldset>
      {rushDays ? (
        <label className="sl-check">
          <input type="checkbox" checked={rush} onChange={(event) => set({ rush: event.target.checked })} />
          {t('s.offer.rush', { n: rushDays, sum: money(pack.extras.rush_paisa ?? 0) })}
        </label>
      ) : null}
      {products.data?.items.length || needsProduct ? (
        <label className="sf-field">
          <span>{t('s.offer.product')}</span>
          <select className="sf-input" name="offer-product" value={offer.listingId} aria-invalid={notice === 'product' || undefined} onChange={(event) => set({ listingId: event.target.value })}>
            <option value="">{t(needsProduct ? 's.offer.pick' : 's.offer.noProduct')}</option>
            {(products.data?.items ?? []).map((item) => (
              <option key={item.id} value={item.id}>
                {(locale === 'bn' && item.title_bn) || item.title_en}
              </option>
            ))}
          </select>
          {notice === 'product' ? <small role="alert">{t('s.offer.needProduct')}</small> : null}
        </label>
      ) : null}
      <label className="sf-field">
        <span>{t('s.offer.show')}</span>
        <textarea className="sf-input" rows={3} maxLength={2000} value={offer.words} placeholder={t('s.offer.showHint')} onChange={(event) => set({ words: event.target.value })} />
      </label>
      {direct && quote && quote.max_advance_paisa > 0 ? (
        <fieldset className="sl-advance">
          <legend>{t('s.offer.before')}</legend>
          <div>
            {ADVANCES.map((bps) => (
              <button key={bps} type="button" aria-pressed={offer.advanceBps === bps} onClick={() => set({ advanceBps: bps })}>
                {bps ? `${num(bps / 100)}%, ${money(part(bps))}` : t('s.offer.nothing')}
              </button>
            ))}
          </div>
        </fieldset>
      ) : null}
      <details className="sl-moreopts">
        <summary>{t('s.offer.more')}</summary>
        <label className="sf-field">
          <span>{t('hire.w.draftDue')}</span>
          <input className="sf-input" type="date" value={due} min={addDays(dhakaToday(), 1)} max={addDays(dhakaToday(), 90)} onChange={(event) => set({ draftDue: event.target.value })} />
        </label>
      </details>

      {quoted?.key === key && quoted.error ? <ErrorState error={quoted.error} onRetry={() => setAgain((n) => n + 1)} /> : null}
      {quote ? (
        <dl className="sl-sumbox">
          <div>
            <dt>{t(total || nothingNow ? 'mv.p.gets' : 'mv.p.getsMost', { name: first })}</dt>
            <dd>{nothingNow ? t('mv.p.commission') : money(quote.funding_paisa)}</dd>
          </div>
          {nothingNow ? null : (
            <div>
              <dt>{t('mv.p.fee', { pct: pct(quote.fee_bps, locale as FeeLocale) })}</dt>
              <dd>{money(quote.fee_gross_paisa)}</dd>
            </div>
          )}
          {quote.discount_paisa ? (
            <div className="sl-sumbox__off">
              <dt>{quote.promotion ? offerName(quote.promotion, locale as FeeLocale) : t('mv.p.offer')}</dt>
              <dd>−{money(quote.discount_paisa)}</dd>
            </div>
          ) : null}
          <div className="sl-sumbox__all">
            <dt>{t(nothingNow ? 's.offer.now' : total ? 's.find.payAll' : 'mv.p.totalMost')}</dt>
            <dd data-testid="hire-total">{sum}</dd>
          </div>
        </dl>
      ) : quoted?.key === key ? null : (
        <Holding height={122} />
      )}
      {quote && quote.funding_paisa > 0 ? (
        <PlanSaving
          view={{ creatorPaisa: quote.funding_paisa, grossPaisa: quote.fee_gross_paisa, discountPaisa: quote.discount_paisa, feePaisa: quote.fee_paisa, totalPaisa: quote.total_paisa, feeBps: quote.fee_bps, offer: quote.promotion }}
        />
      ) : null}
      {fair && range.data ? (
        <p className="sf-soft" data-testid="fair-price">
          <b>{t(fair.word)}</b> {t('s.offer.usual', { low: money(range.data.low_paisa ?? 0), high: money(range.data.high_paisa ?? 0) })}
        </p>
      ) : null}
      {steps.length ? (
        <ol className="sl-plan" data-testid="offer-steps">
          {steps.map(([at, what]) => (
            <li key={at}>
              <span>{at}</span>
              <span>{what}</span>
            </li>
          ))}
        </ol>
      ) : null}
      {quote && quote.funding_paisa > 0 ? (
        <DealOffers locked={quote.locked} context={{ place: 'DEAL', deal_type: 'HIRE', amount_paisa: quote.funding_paisa }} onChanged={() => setAgain((n) => n + 1)} />
      ) : null}
      {quote?.problem ? <p className="notice notice--bad">{t(`hire.w.problem.${quote.problem}` as StringKey)}</p> : null}
      {notice === 'changed' ? (
        <p className="notice notice--warn" role="alert" data-testid="quote-changed">
          {quote ? t('s.offer.changed', { sum }) : t('s.offer.changing')}
        </p>
      ) : null}
      {error ? <ErrorState error={error} /> : null}
      {direct ? (
        <div className="sl-direct">
          <p>{t('s.offer.direct', { name: first })}</p>
          <label className="sl-check">
            <input type="checkbox" name="offer-consent" checked={offer.consent} aria-invalid={notice === 'consent' || undefined} onChange={(event) => set({ consent: event.target.checked })} />
            {t('s.offer.consent')}
          </label>
          {notice === 'consent' && !offer.consent ? <small role="alert">{t('s.offer.needConsent')}</small> : null}
        </div>
      ) : quote?.protection === 'ESCROW' ? (
        <p className="sf-soft">{t('hire.w.protection.ESCROW')}</p>
      ) : null}
      {quote?.problem ? null : (
        <button type="button" className="sf-btn sf-btn--main sf-btn--big" disabled={busy || !quote} onClick={() => void send()} data-testid="send-offer">
          {t('s.offer.send')}
        </button>
      )}
      <button type="button" className="sf-link" onClick={onSell}>
        {t('s.offer.orSell', { name: first })}
      </button>
      {quote && !quote.problem ? (
        <div className="mv-bar sl-paybar" data-testid="price-bar">
          <span className="mv-grow">
            <span>{t(nothingNow ? 's.offer.now' : total ? 's.find.payAll' : 'mv.p.totalMost')}</span>
            <b>{sum}</b>
          </span>
          <button type="button" className="sf-btn sf-btn--main" disabled={busy} onClick={() => void send()}>
            {t('s.offer.send')}
          </button>
        </div>
      ) : null}
    </section>
  );
}

function Sent({ name, hours, respondBy, id }: { name: string; hours: number | undefined; respondBy: string | null; id: string }) {
  const { t, count, whenDay } = useSums();
  return (
    <section className="sf-card sl-offer" data-testid="offer-sent" role="status">
      <span className="sl-sent" aria-hidden="true">
        <svg width="27" height="27" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round">
          <path d="m5 12.5 4.5 4.5L19 7.5" />
        </svg>
      </span>
      <h2>{t('s.offer.sent', { name })}</h2>
      <p>{respondBy ? t('s.offer.until', { when: whenDay(respondBy) }) : t('s.offer.hours', { n: count(hours ?? 48) })}</p>
      <Link className="sf-btn sf-btn--main sf-btn--big" href={`/creators/hires/${id}`} data-testid="follow-job">
        {t('s.offer.follow')}
      </Link>
    </section>
  );
}
