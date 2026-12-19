'use client';

import { DealOffers, FeeBreakdown } from '@/components/fees/FeeBreakdown';
import type { QuoteView } from '@/lib/hire-work';

/** A hire before the seller says yes: its numbers, the offer and the code field. */
export function HireFee({ quote, onChanged }: { quote: QuoteView; onChanged: () => void }) {
  return (
    <FeeBreakdown
      view={{
        creatorPaisa: quote.funding_paisa,
        grossPaisa: quote.fee_gross_paisa,
        discountPaisa: quote.discount_paisa,
        feePaisa: quote.fee_paisa,
        totalPaisa: quote.total_paisa,
        feeBps: quote.fee_bps,
        offer: quote.promotion,
      }}
    >
      {quote.funding_paisa > 0 ? (
        <DealOffers locked={quote.locked} context={{ place: 'DEAL', deal_type: 'HIRE', amount_paisa: quote.funding_paisa }} onChanged={onChanged} />
      ) : null}
    </FeeBreakdown>
  );
}
