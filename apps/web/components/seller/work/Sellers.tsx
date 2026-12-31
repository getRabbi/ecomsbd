'use client';

import { ContractCard } from '@/components/market/ContractCard';
import { Holding, Nothing, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import type { ContractView } from '@/lib/market-deals';
import { useApi } from '@/lib/useApi';
import { useReviewDeals } from '@/lib/use-review-deals';

/** The creators who sell for the shop (V5 §5.4.5): terms, clicks, posts, pause / end, review. */
export function Sellers() {
  const { t } = useSums();
  const contracts = useApi<{ items: ContractView[] }>('/market/contracts');
  const { items, opens } = useReviewDeals(contracts.data?.items ?? []);
  if (contracts.error && !contracts.data) return <ErrorState error={contracts.error} onRetry={contracts.reload} />;
  if (!contracts.data) return <Holding height={200} />;
  if (!items.length) return <Nothing title={t('s.sell.none')} hint={t('s.sell.noneHint')} />;
  return (
    <>
      {items.map((contract) => (
        <ContractCard key={contract.id} contract={contract} side="SELLER" reviewsOpen={opens(contract)} onChanged={contracts.reload} />
      ))}
    </>
  );
}
