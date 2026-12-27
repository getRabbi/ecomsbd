'use client';

import '@/lib/market-v2-register';
import './market-v2.css';

import type { useDiscoveryEvents } from '@/components/market/useDiscoveryEvents';
import type { ExploreCard } from '@/lib/hire-explore';
import type { Served } from '@/lib/hire-signals';
import type { StringKey } from '@/lib/i18n';
import { fromExplore, type CreatorModel } from '@/lib/market-v2';
import { useSession } from '@/lib/session';

import type { CreatorActions } from './actions';
import { CreatorCardV2 } from './CreatorCardV2';

export interface Comparing {
  has: (handle: string) => boolean;
  full: boolean;
  toggle: (creator: CreatorModel) => void;
}

/** Creators found by the search, as cards; each seen and opened card is counted as before. */
export function ExploreGrid({
  page,
  items = page.items,
  offset = 0,
  actions,
  events,
  format,
  compare,
  quote,
  side = false,
}: {
  page: Served & { items: ExploreCard[] };
  /** Some of the page's creators (the others are on the screen already). */
  items?: ExploreCard[];
  offset?: number;
  actions: CreatorActions;
  events: ReturnType<typeof useDiscoveryEvents>;
  format?: string | null;
  compare?: Comparing;
  quote?: boolean;
  /** Sideways on a phone (Home). */
  side?: boolean;
}) {
  const { t } = useSession();
  return (
    <div className={side ? 'mv-cards mv-cards--side' : 'mv-cards'}>
      {items.map((card) => {
        const creator = fromExplore(card);
        const reason = card.reasons[0];
        return (
          <CreatorCardV2
            key={card.handle}
            cardRef={events.watch(card.handle, {
              surface: 'explore', request_id: page.request_id ?? '', position: offset + page.items.indexOf(card) + 1,
            })}
            onOpen={() => events.track({ type: 'open', creator_handle: card.handle, surface: 'explore' })}
            subject={{ creator }}
            actions={actions}
            format={format}
            quote={quote}
            why={reason ? t(`hire.ex.reason.${reason}` as StringKey) : null}
            compare={compare ? { on: compare.has(card.handle), full: compare.full, toggle: () => compare.toggle(creator) } : undefined}
          />
        );
      })}
    </div>
  );
}
