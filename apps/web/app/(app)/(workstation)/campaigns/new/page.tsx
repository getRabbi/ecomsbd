'use client';

import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense } from 'react';

import { CampaignBuilder, useCampaignLabels } from '@/components/CampaignBuilder';
import { CreditBars } from '@/components/fees/CreditBars';
import { PageHeader } from '@/components/shell';

export default function NewCampaignPage() {
  return (
    <Suspense>
      <NewCampaign />
    </Suspense>
  );
}

function NewCampaign() {
  const { t } = useCampaignLabels();
  const router = useRouter();
  const kind = useSearchParams().get('kind') === 'FLOW' ? 'FLOW' : 'ONE_OFF';
  return (
    <>
      <PageHeader title={t(kind === 'FLOW' ? 'cmp.newFlow' : 'cmp.new')} subtitle={t('cmp.subtitle')} />
      <div className="content">
        {/* Plans (Q3): SMS left before the send, with Top up. */}
        <CreditBars kinds={['SMS']} compact />
        <Link href="/campaigns">← {t('cmp.back')}</Link>
        <CampaignBuilder kind={kind} onSaved={(saved) => router.push(`/campaigns/${saved.id}`)} />
      </div>
    </>
  );
}
