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
  label,
  onOpen,
}: {
  deal: { slug: string; deal_mode?: string };
  where?: FeedPosition | null;
  taken?: boolean;
  main?: boolean;
  className?: string;
  /** Other words for an open deal (Home's list: "Get link", "Apply"). */
  label?: string;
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
      {label ?? t(!deal.deal_mode || deal.deal_mode === 'OPEN' ? 'mv.take' : 'deal.apply')}
    </Link>
  );
}

/** Why a deal is shown. The chip of a new deal is one word, made to sit on a photo. */
export function useDealReason() {
  const { t, locale } = useSession();
  return (chip: ReasonChip) => (chip.code === 'NEW' ? t('mv.d.new') : chipText(chip, locale));
}

export interface DealFeed {
  request_id: string;
  items: (DiscoveryItem & { item_kind?: string })[];
}
