'use client';

import { useEffect, useState, type ReactNode } from 'react';

import { CodeField } from '@/components/fees/CodeField';
import { FeeChangeBanner } from '@/components/fees/FeeChangeBanner';
import { PhoneUnlock } from '@/components/fees/PhoneUnlock';
import { Row } from '@/components/ui';
import {
  feeLines,
  feesCopy,
  fillFee,
  offerName,
  pct,
  taka,
  viewOfDeal,
  viewOfQuote,
  type CodeContext,
  type DealQuote,
  type FeeView,
  type MyOffers,
  type Offer,
} from '@/lib/fees';
import { planName, planSaving, plansCopy } from '@/lib/plans';
import { useSession } from '@/lib/session';
import { parseSiteConfig } from '@/lib/site-config';
import { useApi } from '@/lib/useApi';

/** Fees program P6: what the creator gets, the ecomsbd fee, the offer and what the seller pays. */
export function FeeBreakdown({ view, held = false, children }: { view: FeeView; held?: boolean; children?: ReactNode }) {
  const { locale } = useSession();
  const c = feesCopy[locale];
  const site = useApi<unknown>('/public/site-config');
  const payout = (site.data ? parseSiteConfig(site.data).pricing : null)?.payout_fee_bps ?? 0;
  return (
    <div data-testid="fee-breakdown">
      {feeLines(view, locale).map((line) => (
        <Row
          key={line.key}
          label={line.key === 'total' ? <strong>{line.label}</strong> : line.label}
          value={
            <span data-testid={`fee-${line.key}`} style={line.key === 'offer' ? { color: 'var(--good)' } : undefined}>
              {line.value}
            </span>
          }
        />
      ))}
      <PlanSaving view={view} />
      {view.feeBps != null ? <FeeChangeBanner inline /> : null}
      {held ? <p className="notice notice--warn">{c.review}</p> : null}
      <p className="card__hint">{payout ? fillFee(c.creatorsFreePayout, { payout: pct(payout, locale) }) : c.creatorsFree}</p>
      {children}
    </div>
  );
}

/** What the same work would cost on a plan with a smaller fee, when that is less. */
export function PlanSaving({ view }: { view: FeeView }) {
  const { locale } = useSession();
  // Plans (Q3): a deal being written knows its rate; the shop's plan is the one with that rate.
  const quoted = view.feeBps != null;
  const site = useApi<unknown>(quoted ? '/public/site-config' : null);
  const plans = (site.data ? parseSiteConfig(site.data).pricing : null)?.plans ?? [];
  const current = plans.find((plan) => plan.seller_fee_bps === view.feeBps)?.code ?? 'free';
  const saving = quoted ? planSaving(plans, current, view.creatorPaisa, view.feePaisa) : null;
  if (!saving) return null;
  return (
    <p className="card__hint" data-testid="fee-plan-save">
      {fillFee(plansCopy[locale].saveLine, { name: planName(saving.plan, locale), fee: taka(saving.feePaisa, locale), save: taka(saving.savePaisa, locale) })}
    </p>
  );
}

/** The offer waiting for a proved phone, and the code field, under a deal's numbers. */
export function DealOffers({ locked, context, onChanged }: { locked: Offer | null; context: CodeContext; onChanged: () => void }) {
  return (
    <>
      {locked ? <PhoneUnlock offer={locked} onDone={onChanged} /> : null}
      <CodeField context={context} onUsed={onChanged} />
    </>
  );
}

/** A deal being written: asks the API a moment after the price stops changing. */
export function DealFee({ type, amountPaisa, note }: { type: 'COMMISSION' | 'SPONSOR'; amountPaisa: number | null; note?: string }) {
  const { locale } = useSession();
  const [asked, setAsked] = useState(amountPaisa);
  useEffect(() => {
    const timer = setTimeout(() => setAsked(amountPaisa), 400);
    return () => clearTimeout(timer);
  }, [amountPaisa]);
  const quote = useApi<DealQuote>(asked ? '/promotions/quote' : null, { type, amount: asked });
  if (!amountPaisa || !quote.data) return null;
  const { promotion, locked } = quote.data;
  return (
    <FeeBreakdown view={viewOfQuote(quote.data)}>
      {note ? <p className="card__hint">{note}</p> : null}
      {type === 'COMMISSION' && promotion ? (
        <p className="card__hint">
          {fillFee(feesCopy[locale].upTo, { name: offerName(promotion, locale), amount: taka(promotion.up_to_paisa, locale) })}
        </p>
      ) : null}
      <DealOffers locked={locked} context={{ place: 'DEAL', deal_type: type, amount_paisa: asked ?? undefined }} onChanged={quote.reload} />
    </FeeBreakdown>
  );
}

/** A deal already made. Only one with an offer asks for the offer's name and its state. */
export function MadeDealFee({
  dealId,
  creatorPaisa,
  feePaisa,
  discountPaisa,
  promotionId,
}: {
  dealId: string;
  creatorPaisa: number;
  feePaisa: number;
  discountPaisa?: number | null;
  promotionId?: string | null;
}) {
  const mine = useApi<MyOffers>(promotionId ? '/promotions/mine' : null).data;
  return (
    <FeeBreakdown
      view={viewOfDeal(creatorPaisa, feePaisa, discountPaisa ?? 0, mine?.used.find((offer) => offer.id === promotionId))}
      held={mine?.held.includes(dealId) ?? false}
    />
  );
}
