import { addDays, dhakaToday, type QuoteView } from './hire-work.ts';

/** An offer for a paid job as the seller fills it in (seller app final, S4). */
export interface Offer {
  packageId: string;
  rush: boolean;
  listingId: string;
  words: string;
  /** Empty: the package's own days from today. */
  draftDue: string;
  advanceBps: number;
  consent: boolean;
}

/** What the API needs for this offer: `total_paisa` is the sum on the screen, so another one now sends nothing. */
export function offerBody(handle: string, offer: Offer, quote: QuoteView, days: number) {
  return {
    creator_handle: handle,
    package_id: offer.packageId,
    rush: offer.rush,
    instructions: offer.words.trim(),
    draft_due: offer.draftDue || addDays(dhakaToday(), days),
    listing_id: offer.listingId || null,
    accept_unprotected: offer.consent,
    advance_bps: quote.max_advance_paisa > 0 ? offer.advanceBps : 0,
    total_paisa: quote.total_paisa,
  };
}

/** The first thing still missing, or nothing. */
export function missingIn(offer: Offer, quote: QuoteView | null, needsProduct: boolean): 'price' | 'product' | 'consent' | null {
  if (needsProduct && !offer.listingId) return 'product';
  if (!quote || quote.problem) return 'price';
  return quote.protection === 'DIRECT_UNPROTECTED' && !offer.consent ? 'consent' : null;
}
