'use client';

import Link from 'next/link';
import { useState } from 'react';

import { useDiscoveryEvents } from '@/components/market/useDiscoveryEvents';
import { dealHref } from '@/lib/discovery';
import type { RateCardView } from '@/lib/hire';
import type { DealMatches, TodayAnswer } from '@/lib/market-v2';
import { useSession } from '@/lib/session';
import { useApi, type AsyncState } from '@/lib/useApi';

import { useFormatLabel } from './CreatorCardV2';
import { shopHref } from './DealCards';
import { TodayRail } from './TodayRail';

/** Shops' cards of the last 24 hours, and the creator's own: each opens to a deal or a shop. */
export function StudioToday({ today }: { today: AsyncState<TodayAnswer<DealMatches>> }) {
  const { t } = useSession();
  const formatLabel = useFormatLabel();
  const events = useDiscoveryEvents();
  const [composing, setComposing] = useState(false);
  const rates = useApi<RateCardView>(composing ? '/rate-card' : null);
  if (!today.data) return null;
  return (
    <TodayRail
      side="CREATOR"
      answer={today.data}
      title={t('mv.today')}
      attach={{
        field: 'package_id',
        label: t('mv.c.package'),
        none: t('mv.c.packageNone'),
        options: (rates.data?.packages ?? []).map((pack) => ({ id: pack.id, label: pack.title ?? formatLabel(pack.format) })),
      }}
      onAttachNeeded={() => setComposing(true)}
      onOpen={(card) => {
        if (card.attachment?.type === 'LISTING') events.track({ type: 'open', listing_id: card.attachment.id, surface: 'today' });
      }}
      onChanged={today.reload}
      renderAction={(card) => {
        const deal = card.attachment?.type === 'LISTING' ? card.attachment : null;
        return (
          <>
            <Link className={deal ? 'mv-btn' : 'mv-btn mv-btn--main'} href={shopHref(card.by.id)}>
              {t('mv.seeShop')}
            </Link>
            {deal ? (
              <Link className="mv-btn mv-btn--main" href={dealHref(deal.slug, null)} data-testid="today-deal">
                {t('mv.seeDeal')}
              </Link>
            ) : null}
          </>
        );
      }}
    />
  );
}
