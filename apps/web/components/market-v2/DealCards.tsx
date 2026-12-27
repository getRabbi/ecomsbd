'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import Link from 'next/link';
import type { Ref } from 'react';

import { useDiscoveryEvents } from '@/components/market/useDiscoveryEvents';
import { LoadingBlock } from '@/components/ui';
import { chipText, dealHref, takeHref, type DiscoveryItem, type FeedPosition, type ReasonChip } from '@/lib/discovery';
import type { StringKey } from '@/lib/i18n';
import { cardEarnPaisa } from '@/lib/listings';
import { ratingText } from '@/lib/market-trust';
import type { DealFields, DealShop } from '@/lib/market-v2';
import { formatPaisa } from '@/lib/money';
import { creatorActs, meGate, verifyHref } from '@/lib/personas';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import type { AsyncState } from '@/lib/useApi';
import { categoryText } from '@/lib/words';

import { Photo } from './Face';
import { Line, Star, TICK } from './icons';

/** Three deals in a row; the feed page has the rest. */
const ROW = 3;

export const shopHref = (id: string) => `/studio/brands?shop=${encodeURIComponent(id)}`;

/** What a shop sells, in words: its profile's own category, else the kind it signed up with. */
export function useShopKind(): (code: string | null | undefined) => string | null {
  const { t, locale } = useSession();
  return (code) => {
    if (!code || code === 'OTHER') return null;
    return /^[A-Z_]+$/.test(code) ? t(`onb.category.${code}` as StringKey) : categoryText(code, locale);
  };
}

/** What a deal pays per delivered parcel, by its own terms. */
export const dealPay = (deal: DealFields): number => cardEarnPaisa(deal as unknown as Parameters<typeof cardEarnPaisa>[0]);

export function useDealTitle(): (deal: Pick<DealFields, 'title_en' | 'title_bn'>) => string {
  const { locale } = useSession();
  return (deal) => (locale === 'bn' && deal.title_bn) || deal.title_en;
}

/**
 * "Take this deal" in the creator's real state: verify first, in review, taken. It opens the
 * deal with its confirm step, so the terms are read before anything is agreed.
 */
export function TakeButton({
  deal,
  where = null,
  taken = false,
  main = true,
  className = '',
  onOpen,
}: {
  deal: { slug: string; deal_mode?: string };
  where?: FeedPosition | null;
  taken?: boolean;
  main?: boolean;
  className?: string;
  onOpen?: () => void;
}) {
  const { t } = useSession();
  const { me } = useShop();
  const gate = meGate(me, creatorActs(me));
  const look = `mv-btn${main ? ' mv-btn--main' : ''} ${className}`;
  if (taken) {
    return (
      <Link className={`${look} mv-btn--done`} href={dealHref(deal.slug, null)}>
        {t('mv.taken')}
      </Link>
    );
  }
  if (gate === 'pending') {
    return (
      <button type="button" className={look} disabled data-gate={gate}>
        {t('net.pending')}
      </button>
    );
  }
  if (gate !== 'open') {
    return (
      <Link className={look} href={verifyHref('CREATOR')} data-gate={gate}>
        {t('mv.verifyToTake')}
      </Link>
    );
  }
  return (
    <Link className={look} href={takeHref(deal.slug, where)} onClick={onOpen} data-testid="deal-take">
      {t(!deal.deal_mode || deal.deal_mode === 'OPEN' ? 'mv.take' : 'deal.apply')}
    </Link>
  );
}

/** ★ rating (n) and "Pays on time"; only what is known. */
function ShopStrip({ shop, paysOnTime }: { shop: DealShop | null | undefined; paysOnTime: boolean }) {
  const { t, locale } = useSession();
  const rated = shop?.rating_avg && shop.reviews;
  if (!rated && !paysOnTime) return null;
  return (
    <div className="mv-strip">
      {rated ? (
        <span className="mv-row">
          <Star />
          <b role="img" aria-label={t('mv.stars', { rating: ratingText(shop.rating_avg ?? '', locale) })}>
            {ratingText(shop.rating_avg ?? '', locale)}
          </b>
          <span>({t('mv.p.fact.reviews', { n: shop.reviews ?? 0 })})</span>
        </span>
      ) : null}
      {paysOnTime ? <b className="mv-goodword">{t('mv.paysOnTime')}</b> : null}
    </div>
  );
}

/** Why a deal is shown. The chip of a new deal is one word, made to sit on a photo. */
export function useDealReason() {
  const { t, locale } = useSession();
  return (chip: ReasonChip) => (chip.code === 'NEW' ? t('mv.d.new') : chipText(chip, locale));
}

function DealCardV2({ item, where, cardRef, onOpen }: { item: DiscoveryItem; where: FeedPosition; cardRef?: Ref<HTMLElement>; onOpen: () => void }) {
  const { t, locale } = useSession();
  const reasonOf = useDealReason();
  const title = useDealTitle()(item);
  const reason = item.reason_chips[0];
  return (
    <article className="mv-card mv-deal" ref={cardRef} data-testid="deal-card">
      <div className="mv-card__photo">
        <Photo name={title} url={item.image_urls[0] ?? null} niche={item.category} />
        <span className="mv-pill mv-deal__shop">{item.seller_name}</span>
        <span className="mv-card__price mv-deal__pay">
          <b>{formatPaisa(dealPay(item), { locale })}</b>
          <span>{t('mv.h.perDelivery')}</span>
        </span>
      </div>
      <div className="mv-card__body">
        <h3>
          <Link href={dealHref(item.slug, where)} onClick={onOpen}>
            {title}
          </Link>
        </h3>
        <ShopStrip shop={item.shop} paysOnTime={item.badges.includes('PAYS_ON_TIME')} />
        {reason ? (
          <span className="mv-why">
            <Line d={TICK} size={17} width={3} />
            {reasonOf(reason)}
          </span>
        ) : null}
        <div className="mv-card__actions">
          {item.shop ? (
            <Link className="mv-btn" href={shopHref(item.shop.id)}>
              {t('mv.seeShop')}
            </Link>
          ) : (
            <Link className="mv-btn" href={dealHref(item.slug, where)} onClick={onOpen}>
              {t('mv.seeDeal')}
            </Link>
          )}
          <TakeButton deal={item} where={where} onOpen={onOpen} />
        </div>
      </div>
    </article>
  );
}

export interface DealFeed {
  request_id: string;
  items: (DiscoveryItem & { item_kind?: string })[];
}

/** "Deals that fit you": the first three deals of the creator's own feed. */
export function DealsForYou({ feed }: { feed: AsyncState<DealFeed> }) {
  const { t } = useSession();
  const events = useDiscoveryEvents();
  const deals = (feed.data?.items ?? []).filter((item) => !item.item_kind || item.item_kind === 'listing' || item.item_kind === 'new_from_followed').slice(0, ROW);
  if (!feed.data && !feed.error) {
    return (
      <section className="mv-panel mv-wait">
        <LoadingBlock rows={3} columns={3} />
      </section>
    );
  }
  if (!feed.data || !deals.length) return null;
  const request = feed.data.request_id;
  return (
    <section className="mv-block" data-testid="home-studio-feed">
      <div className="mv-head">
        <h2>{t('mv.d.fit')}</h2>
        <Link href="/studio/opportunities" className="mv-more">
          {t('mv.d.all')}
        </Link>
      </div>
      <div className="mv-cards mv-cards--side">
        {deals.map((item) => {
          const where: FeedPosition = { surface: 'home', request_id: request, position: item.position };
          return (
            <DealCardV2
              key={item.id}
              item={item}
              where={where}
              cardRef={events.watch(item.id, where)}
              onOpen={() => events.track({ type: 'open', listing_id: item.id, ...where })}
            />
          );
        })}
      </div>
    </section>
  );
}
