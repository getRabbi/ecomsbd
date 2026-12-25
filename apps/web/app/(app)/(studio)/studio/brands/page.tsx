'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense, useState } from 'react';

import { RatingBadge, ReviewsBlock } from '@/components/market/TrustViews';
import { GatedAction } from '@/components/network/Access';
import { PageHeader } from '@/components/shell';
import { Card, Chip, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import type { StringKey } from '@/lib/i18n';
import { creatorActs } from '@/lib/personas';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { featureOpen } from '@/lib/features';
import { useApi } from '@/lib/useApi';
import { categoryText } from '@/lib/words';

/**
 * WP "Two personas" (B3): Brands, the shops a creator can work with. Cards
 * (logo, category, active deals and campaigns, the delivered-rate band from
 * k = 5, pays-on-time, rating) and a shop's profile with its open deals and
 * campaigns. Follow is open to every creator; Apply and Message wait for
 * support's approval of the Studio and say so in place.
 */

interface Brand {
  id: string;
  name: string;
  category: string | null;
  initial: string;
  active_deals: number;
  active_campaigns: number;
  delivered_band: string | null;
  pays_on_time: boolean;
  rating: string | null;
  rating_avg?: string | null;
  reviews?: number;
  following: boolean;
  /** Network-first P5: the shop profile (a70001). */
  about_en?: string | null;
  about_bn?: string | null;
  shop_category?: string | null;
  city?: string | null;
  facebook_page?: string | null;
  website?: string | null;
  logo_url?: string | null;
  cover_url?: string | null;
  deals?: { id: string; slug: string; title_en: string; title_bn: string | null }[];
  campaigns?: { id: string; title: string; category: string | null }[];
}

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
  return (
    <>
      <PageHeader title={t('nav.brands')} subtitle={t('net.brands.subtitle')} />
      <div className="content">{shop ? <BrandProfile id={shop} /> : <BrandList />}</div>
    </>
  );
}

function BrandFacts({ brand }: { brand: Brand }) {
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

function BrandLogo({ brand, large = false }: { brand: Brand; large?: boolean }) {
  return brand.logo_url ? (
    // eslint-disable-next-line @next/next/no-img-element
    <img className={`netavatar${large ? ' netavatar--lg' : ''}`} src={brand.logo_url} alt="" width={large ? 72 : 40} height={large ? 72 : 40} />
  ) : (
    <span className={`netavatar${large ? ' netavatar--lg' : ''}`} aria-hidden="true">
      {brand.initial}
    </span>
  );
}

function FollowButton({ brand, onChanged }: { brand: Brand; onChanged: () => void }) {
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
  const brands = useApi<{ items: Brand[] }>('/network/brands');
  if (brands.error) return <ErrorState error={brands.error} onRetry={brands.reload} />;
  if (!brands.data) return <LoadingBlock rows={3} columns={2} />;
  if (!brands.data.items.length) {
    return (
      <Card>
        <EmptyState title={t('net.brands.empty')} hint={t('net.brands.emptyHint')} />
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
  const { t, locale } = useSession();
  const { me } = useShop();
  const brand = useApi<Brand>(`/network/brands/${encodeURIComponent(id)}`);
  const acts = creatorActs(me);
  if (brand.error) return <ErrorState error={brand.error} onRetry={brand.reload} />;
  if (!brand.data) return <LoadingBlock rows={3} columns={2} />;
  const data = brand.data;
  const open = (data.deals?.length ?? 0) + (data.campaigns?.length ?? 0) > 0;
  return (
    <>
      <Link href="/studio/brands" className="btn btn--ghost btn--sm">
        ← {t('net.brands.back')}
      </Link>
      <section className="profilehead" data-testid="brand-profile">
        <div className="profilehead__cover" style={data.cover_url ? { backgroundImage: `url(${data.cover_url})`, backgroundSize: 'cover', backgroundPosition: 'center' } : undefined} />
        <div className="profilehead__body">
          <BrandLogo brand={data} large />
          <div className="profilehead__text">
            <h2>{data.name}</h2>
            <BrandFacts brand={data} />
          </div>
        </div>
      </section>
      {(locale === 'bn' ? data.about_bn ?? data.about_en : data.about_en ?? data.about_bn) || data.facebook_page || data.website ? (
        <Card title={t('sp.about')}>
          <div className="card__body stack" data-testid="brand-about">
            {(locale === 'bn' ? data.about_bn ?? data.about_en : data.about_en ?? data.about_bn) ? (
              <p>{locale === 'bn' ? data.about_bn ?? data.about_en : data.about_en ?? data.about_bn}</p>
            ) : null}
            <div className="chiprow">
              {data.facebook_page ? (
                <a className="btn btn--sm" href={data.facebook_page} target="_blank" rel="noopener noreferrer">
                  {t('sp.facebook')}
                </a>
              ) : null}
              {data.website ? (
                <a className="btn btn--sm" href={data.website} target="_blank" rel="noopener noreferrer">
                  {t('sp.website')}
                </a>
              ) : null}
            </div>
          </div>
        </Card>
      ) : null}
      <div className="stickybar">
        <FollowButton brand={data} onChanged={brand.reload} />
        <GatedAction available={acts} label={t('net.brands.message')} href="/studio/inbox" testId="brand-message" />
      </div>
      <Card title={t('nav.reviews')}>
        <ReviewsBlock key={id} path={`/network/brands/${encodeURIComponent(id)}/reviews`} />
      </Card>
      <Card title={t('nav.opportunities')}>
        {open ? (
          <ul className="linklist">
            {(data.deals ?? []).map((deal) => (
              <li key={deal.id} className="homestep homestep--row">
                <span className="homestep__text">
                  <strong>{(locale === 'bn' ? deal.title_bn : null) ?? deal.title_en}</strong>
                </span>
                <GatedAction available={acts} label={t('net.brands.apply')} href={`/studio/deals/${deal.slug}`} />
              </li>
            ))}
            {(data.campaigns ?? []).map((campaign) => (
              <li key={campaign.id} className="homestep homestep--row">
                <span className="homestep__text">
                  <strong>{campaign.title}</strong>
                </span>
                <GatedAction
                  available={acts && featureOpen(me, 'campaigns')}
                  label={t('net.brands.apply')}
                  href={`/studio/opportunities/${campaign.id}`}
                />
              </li>
            ))}
          </ul>
        ) : (
          <p className="card__hint">{t('net.brands.noActive')}</p>
        )}
      </Card>
    </>
  );
}
