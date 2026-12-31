'use client';

import '@/lib/market-v2-register';
import '@/lib/studio-final-register';
import './studio.css';
import Link from 'next/link';
import { useState } from 'react';

import { toast } from '@/components/glass/toast';
import { PlatformMark, Star } from '@/components/market-v2/icons';
import { dealPay, TakeButton, useDealTitle, type DealFeed } from '@/components/market-v2/DealCards';
import { useDiscoveryEvents } from '@/components/market/useDiscoveryEvents';
import { ErrorState } from '@/components/ui';
import { formatName, platformName } from '@/lib/channel';
import { dealHref, type DiscoveryItem, type FeedPosition } from '@/lib/discovery';
import { firstAsked, type OpportunityView } from '@/lib/hire-work';
import { shareLink, type ContractView } from '@/lib/market-deals';
import { ratingText } from '@/lib/market-trust';
import type { AsyncState } from '@/lib/useApi';
import { useApi } from '@/lib/useApi';

import { Holding, Nothing, Thumb, useSums } from './parts';

const CAMPAIGNS = 3;
const PRODUCTS = 6;

const DAY = 86_400_000;

/** Paid campaigns that fit and still take answers: a fixed fee for content. */
export function PaidCampaigns() {
  const { t, num } = useSums();
  const answer = useApi<{ items: OpportunityView[] }>('/opportunities');
  const open = (answer.data?.items ?? []).filter((item) => item.accepting && !item.answered && !item.reasons.length);
  return (
    <section className="sf-block" data-testid="home-campaigns">
      <div className="sf-head">
        <h2 className="sf-title">
          {t('sh2.campaigns')} <small>{t('sh2.campaignsHint')}</small>
        </h2>
        <Link className="sf-link" href="/studio/opportunities?tab=paid_work">
          {open.length > CAMPAIGNS ? t('sh2.viewAllN', { n: open.length }) : t('sh2.viewAll')}
        </Link>
      </div>
      {answer.error && !answer.data ? <ErrorState error={answer.error} onRetry={answer.reload} /> : null}
      {!answer.data && !answer.error ? <Holding height={210} /> : null}
      {answer.data && !open.length ? (
        <div className="sf-card">
          <Nothing title={t('sh2.noCampaigns')} hint={t('sh2.noCampaignsHint')} />
        </div>
      ) : null}
      {open.length ? (
        <div className="sf-campaigns">
          {open.slice(0, CAMPAIGNS).map((item) => (
            <Campaign key={item.id} item={item} num={num} />
          ))}
        </div>
      ) : null}
    </section>
  );
}

function Campaign({ item, num }: { item: OpportunityView; num: (value: string | number) => string }) {
  const { t, locale, money } = useSums();
  const [now] = useState(() => Date.now());
  const first = firstAsked(item);
  const platform = first?.platform ?? null;
  const title = String(item.brief.title ?? '');
  const max = item.brief.per_creator_max_paisa;
  const until = item.brief.timeline?.apply_until;
  // A plain day is open until it ends in Dhaka.
  const left = until ? Math.ceil((Date.parse(until.length === 10 ? `${until}T23:59:59+06:00` : until) - now) / DAY) : null;
  const what = first ? [formatName(first.format, locale), platform ? platformName(platform.toLowerCase()) : null].filter(Boolean).join(' · ') : '';
  return (
    <article className="sf-campaign">
      <div className="sf-campaign__top">
        <PlatformMark code={platform} size={26} />
        <span>{num(what)}</span>
      </div>
      <h3>{title}</h3>
      <div className="sf-campaign__foot">
        <span className="sf-grow">
          {typeof max === 'number' ? <b className="sf-mid">{t('sh2.upTo', { amount: money(max) })}</b> : null}
          {left !== null && left >= 0 ? <span className="sf-soft">{left <= 1 ? t('sh2.lastDay') : t('sh2.daysLeft', { n: left })}</span> : null}
        </span>
        <Link className="sf-btn sf-btn--main" href={`/studio/opportunities/${item.id}`} aria-label={`${t('sh2.brief')}: ${title}`}>
          {t('sh2.brief')}
        </Link>
      </div>
    </article>
  );
}

/**
 * Products to earn on: the creator's own feed, as a list to compare. One press opens the
 * deal with its terms (nothing is agreed here), or copies the link of one already taken.
 */
export function AffiliateProducts({ feed, contracts }: { feed: AsyncState<DealFeed>; contracts: ContractView[] | undefined }) {
  const { t } = useSums();
  const events = useDiscoveryEvents();
  const items = (feed.data?.items ?? []).filter((item) => !item.item_kind || item.item_kind === 'listing' || item.item_kind === 'new_from_followed').slice(0, PRODUCTS);
  const request = feed.data?.request_id ?? '';
  return (
    <section className="sf-block" data-testid="home-products">
      <div className="sf-head">
        <h2 className="sf-title">{t('sh2.products')}</h2>
        <Link className="sf-link" href="/studio/opportunities">
          {t('sh2.viewAll')}
        </Link>
      </div>
      {feed.error && !feed.data ? <ErrorState error={feed.error} onRetry={feed.reload} /> : null}
      {!feed.data && !feed.error ? <Holding height={360} /> : null}
      {feed.data && !items.length ? (
        <div className="sf-card">
          <Nothing title={t('sh2.noProducts')} hint={t('sh2.noProductsHint')} />
        </div>
      ) : null}
      {items.length ? (
        <div className="sf-card sf-card--list">
          <div className="sf-list sf-list--products" role="table" aria-label={t('sh2.products')}>
            <div className="sf-row sf-row--head" role="row">
              {(['product', 'price', 'earn', 'rating', 'action'] as const).map((key) => (
                <span key={key} role="columnheader">
                  {t(`sh2.col.${key}`)}
                </span>
              ))}
            </div>
            {items.map((item) => {
              const where: FeedPosition = { surface: 'home', request_id: request, position: item.position };
              const taken = contracts?.find((row) => row.listing_id === item.id && row.status === 'ACTIVE');
              return (
                <Product
                  key={item.id}
                  item={item}
                  where={where}
                  taken={taken}
                  rowRef={events.watch(item.id, where)}
                  onOpen={() => events.track({ type: 'open', listing_id: item.id, ...where })}
                />
              );
            })}
          </div>
        </div>
      ) : null}
    </section>
  );
}

function Product({ item, where, taken, rowRef, onOpen }: { item: DiscoveryItem; where: FeedPosition; taken: ContractView | undefined; rowRef: (node: HTMLElement | null) => void; onOpen: () => void }) {
  const { t, locale, money, num } = useSums();
  const title = useDealTitle()(item);
  const earn = dealPay(item);
  const rate = item.display_price_paisa > 0 ? Math.round((earn / item.display_price_paisa) * 100) : 0;
  const link = taken?.links.find((row) => row.active);
  const open = !item.deal_mode || item.deal_mode === 'OPEN';
  const rating = item.shop?.rating_avg && item.shop.reviews ? ratingText(item.shop.rating_avg, locale) : null;

  async function copy(code: string) {
    try {
      await navigator.clipboard.writeText(shareLink(code));
      toast(t('se.copied'));
    } catch {
      toast(shareLink(code));
    }
  }

  return (
    <div className="sf-row" role="row" ref={rowRef}>
      <span role="cell" className="sf-what">
        <Thumb url={item.image_urls[0] ?? null} name={title} size={44} />
        <span className="sf-grow">
          <Link href={dealHref(item.slug, where)} onClick={onOpen}>
            <b>{title}</b>
          </Link>
          <span className="sf-soft sf-wide">{item.seller_name}</span>
          <span className="sf-soft sf-narrow">
            {t('sh2.priceEarn', { price: money(item.display_price_paisa) })} <b className="sf-good">{money(earn)}</b>
          </span>
        </span>
      </span>
      <span role="cell" className="sf-c-price">
        {money(item.display_price_paisa)}
      </span>
      <span role="cell" className="sf-c-earn">
        <b className="sf-good">{money(earn)}</b> {rate ? <span className="sf-soft">{num(rate)}%</span> : null}
      </span>
      <span role="cell" className="sf-c-rating">
        {rating ? (
          <>
            <Star /> <b>{rating}</b> <span className="sf-soft">({num(item.shop?.reviews ?? 0)})</span>
          </>
        ) : (
          <span className="sf-soft">{t('sh2.newShop')}</span>
        )}
      </span>
      <span role="cell" className="sf-c-act">
        {link ? (
          <button type="button" className="sf-btn sf-btn--main" onClick={() => void copy(link.code)} aria-label={t('se.copyName', { name: title })}>
            {t('sh2.copyLink')}
          </button>
        ) : (
          <TakeButton deal={item} where={where} taken={Boolean(taken)} onOpen={onOpen} main={false} className={open ? 'sf-take' : 'sf-take sf-take--ask'} label={t(open ? 'sh2.getLink' : 'sh2.apply')} />
        )}
      </span>
    </div>
  );
}
