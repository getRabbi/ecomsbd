'use client';

import Link from 'next/link';

import { PageHeader } from '@/components/shell';
import { Card } from '@/components/ui';
import type { HireView } from '@/lib/hire-work';
import type { ContractView } from '@/lib/market-deals';
import { count } from '@/lib/channel';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { featureOpen } from '@/lib/features';
import { useApi } from '@/lib/useApi';

/**
 * WP "Two personas" (B1): My work, the creator's deals (V5 commission
 * contracts and invitations) and hires (V6 paid work) in one place; each
 * opens its own full screen.
 */
export default function MyWorkPage() {
  const { t, locale } = useSession();
  const { me } = useShop();
  const contracts = useApi<{ items: ContractView[] }>('/market/contracts');
  // D7: hires exist only once paid work was open for this Studio.
  const hires = useApi<{ items: HireView[] }>(me?.hires_open || featureOpen(me, 'direct_hire') || featureOpen(me, 'campaigns') ? '/hires' : null);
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
            <p className="mini__value">{contracts.data ? count(contracts.data.items.length, locale) : '—'}</p>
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
            <p className="mini__value">{hires.data ? count(hires.data.items.length, locale) : '—'}</p>
          </Card>
        </div>
      </div>
    </>
  );
}
