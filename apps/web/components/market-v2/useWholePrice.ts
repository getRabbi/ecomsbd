'use client';

import { shownPrice, type CreatorModel } from '@/lib/market-v2';
import { useApi } from '@/lib/useApi';

/** The price a shop sees of each creator: the whole sum, the fee in it, from the API. Nothing
 *  while it is on its way, and nothing at all when prices are not shown (D9). */
export function useWholePrice(creators: CreatorModel[], priced: boolean): (creator: CreatorModel) => { format: string | null; paisa: number } | null {
  const asked = priced ? [...new Set(creators.map((one) => shownPrice(one)?.paisa ?? 0).filter((paisa) => paisa > 0))].slice(0, 60) : [];
  const totals = useApi<{ items: Record<string, number> }>(asked.length ? '/creators/totals' : null, { amounts: asked.join(',') });
  return (creator) => {
    const price = priced ? shownPrice(creator) : null;
    const total = price?.paisa ? totals.data?.items[price.paisa] : undefined;
    return price && total ? { format: price.format, paisa: total } : null;
  };
}
