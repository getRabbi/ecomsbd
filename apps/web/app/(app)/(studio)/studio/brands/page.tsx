'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense, useState } from 'react';

import { RatingBadge } from '@/components/market/TrustViews';
import { LEFT, Line } from '@/components/market-v2/icons';
import { ShopProfile } from '@/components/market-v2/ShopProfile';
import { PageHeader } from '@/components/shell';
import { Card, Chip, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import type { StringKey } from '@/lib/i18n';
import type { ShopPage } from '@/lib/market-v2';
import { creatorActs } from '@/lib/personas';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { featureOpen } from '@/lib/features';
import { useApi } from '@/lib/useApi';
import { categoryText } from '@/lib/words';

/**
 * WP "Two personas" (B3): Brands, the shops a creator can work with. Cards
 * (logo, category, active deals and campaigns, the delivered-rate band from
 * k = 5, pays-on-time, rating); `?shop=` is one shop's profile (Marketplace V2).
 * Follow is open to every creator; taking a deal and Message wait for
 * support's approval of the Studio and say so in place.
 */

export default function BrandsPage() {
  return (
    <Suspense fallback={null}>
      <Brands />
    </Suspense>
  );
}

function Brands() {
  const { t } = useSession();
  const shop = useSearchParams().get('shop');
  if (shop) return <BrandProfile key={shop} id={shop} />;
  return (
    <>
      <PageHeader title={t('nav.brands')} subtitle={t('net.brands.subtitle')} />
      <div className="content">
        <BrandList />
      </div>
    </>
  );
}

function BrandFacts({ brand }: { brand: ShopPage }) {
  const { t, locale } = useSession();
  return (
    <div className="netcard__meta">
      {brand.shop_category ? <Chip label={categoryText(brand.shop_category, locale)} /> : brand.category ? <Chip label={t(`onb.category.${brand.category}` as StringKey)} /> : null}
      {brand.city ? <span>{brand.city}</span> : null}
      <span>{t('net.brands.deals', { n: brand.active_deals })}</span>
      <span>{t('net.brands.campaigns', { n: brand.active_campaigns })}</span>
      {brand.delivered_band ? <span>{t('net.brands.delivered', { band: brand.delivered_band })}</span> : null}
      {brand.pays_on_time ? <Chip label={t('net.brands.paysOnTime')} tone="good" /> : null}
      <RatingBadge rating_avg={brand.rating_avg} reviews={brand.reviews} />
    </div>
  );
}

function BrandLogo({ brand }: { brand: ShopPage }) {
  return brand.logo_url ? (
    // eslint-disable-next-line @next/next/no-img-element
    <img className="netavatar" src={brand.logo_url} alt="" width={40} height={40} />
  ) : (
    <span className="netavatar" aria-hidden="true">
      {brand.initial}
    </span>
  );
}

function FollowButton({ brand, onChanged }: { brand: ShopPage; onChanged: () => void }) {
  const { t } = useSession();
  const [busy, setBusy] = useState(false);
  async function toggle() {
    setBusy(true);
    try {
      if (brand.following) await api.delete(`/network/brands/${brand.id}/follow`);
      else await api.post(`/network/brands/${brand.id}/follow`, {});
      onChanged();
    } finally {
      setBusy(false);
    }
  }
  return (
    <button type="button" className="btn btn--sm" disabled={busy} aria-pressed={brand.following} onClick={() => void toggle()} data-testid="brand-follow">
      {t(brand.following ? 'net.brands.following' : 'net.brands.follow')}
    </button>
  );
}

function BrandList() {
  const { t } = useSession();
  const brands = useApi<{ items: ShopPage[] }>('/network/brands');
  if (brands.error) return <ErrorState error={brands.error} onRetry={brands.reload} />;
  if (!brands.data) return <LoadingBlock rows={3} columns={2} />;
  if (!brands.data.items.length) {
    return (
      <Card>
        <EmptyState
          icon="store"
          title={t('net.brands.empty')}
          hint={t('net.brands.emptyHint')}
          action={
            <Link className="btn btn--sm" href="/studio/opportunities">
              {t('pal.st.findDeals')}
            </Link>
          }
        />
      </Card>
    );
  }
  return (
    <div className="netcards" data-testid="brand-list">
      {brands.data.items.map((brand) => (
        <article key={brand.id} className="netcard" data-testid="brand-card">
          <div className="netcard__head">
            <BrandLogo brand={brand} />
            <span className="netcard__title">
              <strong>{brand.name}</strong>
            </span>
          </div>
          <BrandFacts brand={brand} />
          <div className="netcard__actions">
            <Link href={`/studio/brands?shop=${brand.id}`} className="btn btn--sm btn--primary">
              {t('net.card.open')}
            </Link>
            <FollowButton brand={brand} onChanged={brands.reload} />
          </div>
        </article>
      ))}
    </div>
  );
}

function BrandProfile({ id }: { id: string }) {
  const { t } = useSession();
  const { me } = useShop();
  const shop = useApi<ShopPage>(`/network/brands/${encodeURIComponent(id)}`);
  return (
    <div className="content">
      <Link href="/studio/brands" className="mv-back mv-back--page">
        <Line d={LEFT} size={19} />
        {t('nav.brands')}
      </Link>
      {shop.error && !shop.data ? <ErrorState error={shop.error} onRetry={shop.reload} /> : null}
      {!shop.data && !shop.error ? <LoadingBlock rows={6} columns={2} /> : null}
      {shop.data ? <ShopProfile shop={shop.data} paidWork={creatorActs(me) && featureOpen(me, 'campaigns')} onChanged={shop.reload} /> : null}
    </div>
  );
}
