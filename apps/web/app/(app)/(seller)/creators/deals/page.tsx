'use client';

import dynamic from 'next/dynamic';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense, useState } from 'react';

import { DealTabs } from '@/components/network/DealTabs';
import { PageHeader } from '@/components/shell';
import { Card, Chip, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import { creatorEarns, type ListingView } from '@/lib/market';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

// Q-1 item 4: the Orders tab (and its courier booking) is its own chunk, loaded
// only when that tab opens, so the Deals list keeps a small first load.
const CreatorOrders = dynamic(() => import('@/components/network/CreatorOrders').then((m) => m.CreatorOrders), {
  ssr: false,
  loading: () => (
    <Card>
      <LoadingBlock rows={4} columns={2} />
    </Card>
  ),
});

const TONE = { ACTIVE: 'good', PENDING_REVIEW: 'warn', REJECTED: 'bad' } as const;

/** D10: Deals, one screen. `?tab=orders` is "Orders from creators" (D6). */
export default function CreatorDealsPage() {
  return (
    <Suspense fallback={null}>
      <Deals />
    </Suspense>
  );
}

function Deals() {
  const { t, locale } = useSession();
  const orders = useSearchParams().get('tab') === 'orders';
  const listings = useApi<{ items: ListingView[] }>(orders ? null : '/market/listings');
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
          <div className="toolbar">
            {/* SellerDeals.dc.html: "Add an order with a creator code" + "Post a deal". */}
            <Link className="btn" href="/creators/deals?tab=orders&add=1" data-testid="deals-add-order">
              {t('pal.net.addOrder')}
            </Link>
            <Link className="btn btn--primary" href="/creators/deals/new" data-testid="post-listing">
              {t('pal.net.postDeal')}
            </Link>
          </div>
        }
      />
      <DealTabs active={orders ? 'orders' : 'deals'} />
      {orders ? (
        <div className="content">
          <CreatorOrders />
        </div>
      ) : (
      <div className="content">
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
      </div>
      )}
    </>
  );
}
