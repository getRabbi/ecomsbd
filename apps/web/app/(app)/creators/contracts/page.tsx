'use client';

import { ContractCard } from '@/components/market/ContractCard';
import { PageHeader } from '@/components/shell';
import { Card, EmptyState, ErrorState } from '@/components/ui';
import type { ContractView } from '@/lib/market-deals';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/** The seller's contracts with creators (V5 §5.4.5): terms, clicks, posts, pause / end. */
export default function CreatorContractsPage() {
  const { t } = useSession();
  const contracts = useApi<{ items: ContractView[] }>('/market/contracts');
  const items = contracts.data?.items ?? [];
  return (
    <>
      <PageHeader title={t('deal.seller.contracts')} subtitle={t('mkt.creatorsSubtitle')} />
      <div className="content">
        {contracts.error ? <ErrorState error={contracts.error} onRetry={contracts.reload} /> : null}
        {contracts.data && items.length === 0 ? (
          <Card>
            <EmptyState title={t('deal.seller.contractsEmpty')} />
          </Card>
        ) : null}
        {items.map((contract) => (
          <ContractCard key={contract.id} contract={contract} side="SELLER" onChanged={contracts.reload} />
        ))}
      </div>
    </>
  );
}
