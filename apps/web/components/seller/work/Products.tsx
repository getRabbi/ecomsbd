'use client';

import Link from 'next/link';
import { useState } from 'react';

import { Card, Chip, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import { earnFromTerms } from '@/lib/listings';
import type { ListingView } from '@/lib/market';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

const TONE = { ACTIVE: 'good', PENDING_REVIEW: 'warn', REJECTED: 'bad' } as const;

/** The products creators sell for the shop: what each pays, and pause, resume or end. */
export function Products() {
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
        {listings.error ? <ErrorState error={listings.error} onRetry={listings.reload} /> : null}
        {error ? <ErrorState error={error} /> : null}
        {/* P2 #3: a placeholder, not a blank area, until the list answers. */}
        {listings.loading ? (
          <Card>
            <LoadingBlock rows={3} />
          </Card>
        ) : null}
        {listings.data && items.length === 0 ? (
          <Card>
            <EmptyState
              icon="document"
              title={t('mkt.deals.empty')}
              action={
                <Link className="btn btn--primary" href="/creators/deals/new">
                  {t('pal.net.postDeal')}
                </Link>
              }
            />
          </Card>
        ) : null}
        {items.map((item) => {
          const perDelivered = earnFromTerms(item.terms, item.display_price_paisa);
          return (
            <Card
              key={item.id}
              title={locale === 'bn' && item.title_bn ? item.title_bn : item.title_en}
              hint={t('mkt.deals.perDelivered', { amount: formatPaisa(perDelivered, { locale }) })}
              actions={<Chip label={t(`mkt.status.${item.status}`)} tone={TONE[item.status as keyof typeof TONE] ?? 'neutral'} />}
            >
              {item.status === 'REJECTED' && item.moderation_reason ? <p className="card__hint">{item.moderation_reason}</p> : null}
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {/* L8: "Your deals" cards open the listing page. */}
                <Link className="btn btn--sm btn--primary" href={`/creators/deals/${item.id}`} data-testid="listing-open">
                  {t('lp.open.card')}
                </Link>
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
    </>
  );
}
