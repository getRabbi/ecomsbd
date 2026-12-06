'use client';

import Link from 'next/link';
import { useState } from 'react';

import { Card, Chip, EmptyState, ErrorState } from '@/components/ui';
import type { FeedItem } from '@/lib/market-deals';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/**
 * The interim Studio feed (WP-M2.5): live deals, newest first, with a
 * category filter. The discovery engine (M5.8) replaces it with For you,
 * Trending, New and Following.
 */
export function StudioFeed() {
  const { t, locale } = useSession();
  const [category, setCategory] = useState<string | null>(null);
  const [offset, setOffset] = useState(0);
  const categories = useApi<{ items: { slug: string; name_en: string; name_bn: string }[] }>('/market/categories');
  const feed = useApi<{ items: FeedItem[]; next_offset: number | null }>('/market/deals', {
    category: category ?? undefined,
    offset,
  });

  return (
    <>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }} role="toolbar" aria-label={t('deal.feed.title')}>
        <button
          type="button"
          className={`btn btn--sm${category === null ? ' btn--primary' : ''}`}
          onClick={() => {
            setCategory(null);
            setOffset(0);
          }}
        >
          {t('deal.feed.all')}
        </button>
        {(categories.data?.items ?? []).map((item) => (
          <button
            key={item.slug}
            type="button"
            className={`btn btn--sm${category === item.slug ? ' btn--primary' : ''}`}
            onClick={() => {
              setCategory(item.slug);
              setOffset(0);
            }}
          >
            {locale === 'bn' ? item.name_bn : item.name_en}
          </button>
        ))}
      </div>
      {feed.error ? <ErrorState error={feed.error} onRetry={feed.reload} /> : null}
      {feed.data && feed.data.items.length === 0 ? (
        <Card>
          <EmptyState title={t('deal.feed.empty')} />
        </Card>
      ) : null}
      <div className="grid2">
        {(feed.data?.items ?? []).map((item) => (
          <Card
            key={item.id}
            title={(locale === 'bn' ? item.title_bn : null) ?? item.title_en}
            hint={`${formatPaisa(item.display_price_paisa, { locale })} · ${t('deal.by', { seller: item.seller_name })}`}
            actions={item.my_contract_status ? <Chip label={t('deal.feed.taken')} tone="good" /> : null}
          >
            {item.image_urls[0] ? (
              // Presigned storage links; no image optimiser on this plan.
              // eslint-disable-next-line @next/next/no-img-element
              <img src={item.image_urls[0]} alt="" loading="lazy" style={{ width: '100%', maxHeight: 180, objectFit: 'cover', borderRadius: 8 }} />
            ) : null}
            <p>
              <strong>{t('deal.perDelivered', { amount: formatPaisa(item.per_delivered_paisa, { locale }) })}</strong>
            </p>
            <Link className="btn btn--primary btn--sm" href={`/studio/deals/${encodeURIComponent(item.slug)}`}>
              {t('deal.open')}
            </Link>
          </Card>
        ))}
      </div>
      {feed.data?.next_offset != null ? (
        <button type="button" className="btn" onClick={() => setOffset(feed.data?.next_offset ?? 0)}>
          {t('deal.feed.more')}
        </button>
      ) : null}
    </>
  );
}
