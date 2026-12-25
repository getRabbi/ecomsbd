'use client';

import { useSearchParams } from 'next/navigation';

import type { PendingReviewsAnswer } from './market-trust';
import { useApi } from './useApi';

/** The deals whose reviews open at once and stand first: the ones waiting for yours, and
 * the one a review notice names (`?reviews=<contract>`). */
export function useReviewDeals<T extends { id: string }>(deals: readonly T[]): { items: T[]; opens: (deal: T) => boolean } {
  const named = useSearchParams().get('reviews');
  const pending = useApi<PendingReviewsAnswer>('/market/reviews/pending');
  const ids = new Set([named, ...(pending.data?.items ?? []).map((item) => item.contract_id)]);
  const opens = (deal: T) => ids.has(deal.id);
  return { items: [...deals].sort((a, b) => Number(opens(b)) - Number(opens(a))), opens };
}
