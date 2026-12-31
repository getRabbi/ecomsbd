'use client';

import { ContractCard } from '@/components/market/ContractCard';
import { Card, EmptyState, ErrorState } from '@/components/ui';
import type { ContractView } from '@/lib/market-deals';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';
import { useReviewDeals } from '@/lib/use-review-deals';

/** The creators who sell for the shop (V5 §5.4.5): terms, clicks, posts, pause / end, review. */
export function Sellers() {
  const { t } = useSession();
  const contracts = useApi<{ items: ContractView[] }>('/market/contracts');
  const { items, opens } = useReviewDeals(contracts.data?.items ?? []);
  return (
    <>
        {contracts.error ? <ErrorState error={contracts.error} onRetry={contracts.reload} /> : null}
        {contracts.data && items.length === 0 ? (
          <Card>
            <EmptyState title={t('deal.seller.contractsEmpty')} />
          </Card>
        ) : null}
        {items.map((contract) => (
          <ContractCard key={contract.id} contract={contract} side="SELLER" reviewsOpen={opens(contract)} onChanged={contracts.reload} />
        ))}
    </>
  );
}
