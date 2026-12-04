'use client';

import { useSearchParams } from 'next/navigation';
import { Suspense } from 'react';

import { DisputesView } from '@/components/market/MoneyViews';
import { PageHeader } from '@/components/shell';
import type { ContractView } from '@/lib/market-deals';
import type { MoneySummary } from '@/lib/market-money';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/** Creator disputes (V5 §3.11, WP-M4.5); `?commission=` opens one about that commission. */
export default function StudioDisputesPage() {
  return (
    <Suspense fallback={null}>
      <CreatorDisputes />
    </Suspense>
  );
}

function CreatorDisputes() {
  const { t } = useSession();
  const commissionId = useSearchParams().get('commission');
  const summary = useApi<MoneySummary>('/market/money/summary');
  const contracts = useApi<{ items: ContractView[] }>('/market/contracts');
  return (
    <>
      <PageHeader title={t('dispute.title')} subtitle={t('dispute.subtitle')} />
      <div className="content">
        <DisputesView
          enabled={summary.data?.disputes_enabled ?? false}
          commissionId={commissionId}
          contracts={(contracts.data?.items ?? []).map((c) => ({
            id: c.id,
            label: `${c.listing.title_en ?? c.id} · ${c.counterpart.name ?? ''}`,
          }))}
        />
      </div>
    </>
  );
}
