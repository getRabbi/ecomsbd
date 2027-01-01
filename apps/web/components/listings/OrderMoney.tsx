'use client';

import { useEffect, useState } from 'react';

import { DealOffers, PlanSaving } from '@/components/fees/FeeBreakdown';
import { useSums } from '@/components/studio/parts';
import { viewOfQuote, type DealQuote } from '@/lib/fees';
import { useApi } from '@/lib/useApi';

/**
 * One order in the shop's own money (NewListing.dc.html): the creator, the ecomsbd fee as the
 * price book asks it, and what is kept. The API is asked a moment after the price stops changing.
 */
export function OrderMoney({ buyerPaisa, earnPaisa, light = false, offers = false }: { buyerPaisa: number; earnPaisa: number; light?: boolean; offers?: boolean }) {
  const { t, money, num } = useSums();
  const [asked, setAsked] = useState(earnPaisa);
  useEffect(() => {
    const timer = setTimeout(() => setAsked(earnPaisa), 400);
    return () => clearTimeout(timer);
  }, [earnPaisa]);
  const quote = useApi<DealQuote>(asked ? '/promotions/quote' : null, { type: 'COMMISSION', amount: asked });
  // The answer for another sum is not shown as this one's.
  const fee = quote.data && quote.data.creator_paisa === earnPaisa ? quote.data : null;
  return (
    <>
      <section className={light ? 'sl-order sl-order--light' : 'sl-order'} aria-label={t('s.post.moneyLabel')} aria-busy={!fee || undefined} data-testid={light ? undefined : 'order-money'}>
        {light ? null : <h2>{t('s.post.oneOrder', { sum: money(buyerPaisa) })}</h2>}
        <dl>
          <dt>{t('s.post.creatorGets')}</dt>
          <dd>{money(earnPaisa)}</dd>
          <dt>{fee ? t('s.post.fee', { pct: num(fee.seller_fee_bps / 100) }) : t('s.post.feeSoon')}</dt>
          <dd>{fee ? money(fee.fee_paisa) : '…'}</dd>
          <dt className="sl-order__keep">{t('s.post.keep')}</dt>
          <dd className="sl-order__keep">{fee ? money(buyerPaisa - fee.seller_total_paisa) : '…'}</dd>
        </dl>
        <p>{t('s.post.before')}</p>
      </section>
      {quote.data && offers ? (
        <div className="sl-order__offers">
          <PlanSaving view={viewOfQuote(quote.data)} />
          <DealOffers locked={quote.data.locked} context={{ place: 'DEAL', deal_type: 'COMMISSION', amount_paisa: asked || undefined }} onChanged={quote.reload} />
        </div>
      ) : null}
    </>
  );
}
