'use client';

import Link from 'next/link';
import { useState } from 'react';

import { PageHeader } from '@/components/shell';
import { Card, Chip, EmptyState, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { creatorEarns, type ListingView } from '@/lib/market';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

const TONE = { ACTIVE: 'good', PENDING_REVIEW: 'warn', REJECTED: 'bad' } as const;

/** The shop's deals (§5.4.2): status, commission and the lifecycle actions. */
export default function CreatorDealsPage() {
  const { t, locale } = useSession();
  const listings = useApi<{ items: ListingView[] }>('/market/listings');
  const [error, setError] = useState<unknown>(null);

  async function act(id: string, action: 'pause' | 'resume' | 'end') {
    setError(null);
    try {
      await api.post(`/market/listings/${id}/${action}`);
      listings.reload();
    } catch (caught) {
      setError(caught);
    }
  }

  const items = listings.data?.items ?? [];
  return (
    <>
      <PageHeader
        title={t('mkt.deals.title')}
        actions={
          <Link className="btn btn--primary" href="/creators/deals/new">
            {t('mkt.overview.newDeal')}
          </Link>
        }
      />
      <div className="content">
        {listings.error ? <ErrorState error={listings.error} onRetry={listings.reload} /> : null}
        {error ? <ErrorState error={error} /> : null}
        {listings.data && items.length === 0 ? (
          <Card>
            <EmptyState
              title={t('mkt.deals.empty')}
              action={
                <Link className="btn btn--primary" href="/creators/deals/new">
                  {t('mkt.overview.newDeal')}
                </Link>
              }
            />
          </Card>
        ) : null}
        {items.map((item) => {
          const rate = item.terms?.rate_bps ?? 0;
          const perDelivered = item.terms?.basis === 'FIXED' ? item.terms.fixed_paisa_per_unit ?? 0 : creatorEarns(item.display_price_paisa, rate);
          return (
            <Card
              key={item.id}
              title={locale === 'bn' && item.title_bn ? item.title_bn : item.title_en}
              hint={t('mkt.deals.perDelivered', { amount: formatPaisa(perDelivered, { locale }) })}
              actions={<Chip label={t(`mkt.status.${item.status}`)} tone={TONE[item.status as keyof typeof TONE] ?? 'neutral'} />}
            >
              {item.status === 'REJECTED' && item.moderation_reason ? <p className="card__hint">{item.moderation_reason}</p> : null}
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {item.status === 'DRAFT' || item.status === 'REJECTED' ? (
                  <Link className="btn btn--sm" href={`/creators/deals/new?id=${item.id}`}>
                    {t('mkt.action.edit')}
                  </Link>
                ) : null}
                {item.status === 'ACTIVE' ? (
                  <button type="button" className="btn btn--sm" onClick={() => void act(item.id, 'pause')}>
                    {t('mkt.action.pause')}
                  </button>
                ) : null}
                {item.status === 'PAUSED' ? (
                  <button type="button" className="btn btn--sm" onClick={() => void act(item.id, 'resume')}>
                    {t('mkt.action.resume')}
                  </button>
                ) : null}
                {item.status !== 'ENDED' ? (
                  <button type="button" className="btn btn--ghost btn--sm" onClick={() => void act(item.id, 'end')}>
                    {t('mkt.action.end')}
                  </button>
                ) : null}
              </div>
            </Card>
          );
        })}
      </div>
    </>
  );
}
