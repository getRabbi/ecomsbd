'use client';

import Link from 'next/link';

import { PageHeader } from '@/components/shell';
import { Card } from '@/components/ui';
import type { HireView } from '@/lib/hire-work';
import type { ContractView } from '@/lib/market-deals';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/**
 * WP "Two personas" (B1): My work, the creator's deals (V5 commission
 * contracts and invitations) and hires (V6 paid work) in one place; each
 * opens its own full screen.
 */
export default function MyWorkPage() {
  const { t } = useSession();
  const contracts = useApi<{ items: ContractView[] }>('/market/contracts');
  const hires = useApi<{ items: HireView[] }>('/hires');
  return (
    <>
      <PageHeader title={t('nav.myWork')} subtitle={t('net.work.subtitle')} />
      <div className="content">
        <div className="grid2" data-testid="my-work">
          <Card
            title={t('net.work.deals')}
            hint={t('net.work.dealsHint')}
            actions={
              <Link href="/studio/deals" className="btn btn--sm btn--primary">
                {t('net.work.open')}
              </Link>
            }
          >
            <p className="mini__value">{contracts.data ? contracts.data.items.length : '—'}</p>
          </Card>
          <Card
            title={t('net.work.hires')}
            hint={t('net.work.hiresHint')}
            actions={
              <Link href="/studio/hires" className="btn btn--sm btn--primary">
                {t('net.work.open')}
              </Link>
            }
          >
            <p className="mini__value">{hires.data ? hires.data.items.length : '—'}</p>
          </Card>
        </div>
      </div>
    </>
  );
}
