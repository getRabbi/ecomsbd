'use client';

// This screen's strings load with it.
import '@/lib/network-screen-register';
import '@/lib/market-v2-register';
import './market-v2.css';
import Link from 'next/link';
import { useState } from 'react';

import { useDiscoveryEvents } from '@/components/market/useDiscoveryEvents';
import { ErrorState } from '@/components/ui';
import type { ExplorePage } from '@/lib/hire-explore';
import { CREATOR_EVENTS, type Served } from '@/lib/hire-signals';
import { fromFeed, nichesOf, type Matches } from '@/lib/market-v2';
import { reasonText, SELLER_CARD_EVENTS, type SellerFeedPage } from '@/lib/seller-feed';
import { useSession } from '@/lib/session';
import { type AsyncState, useApi } from '@/lib/useApi';
import { categoryText } from '@/lib/words';

import type { CreatorActions } from './actions';
import { CardSkeletons, CreatorCardV2 } from './CreatorCardV2';
import { ExploreGrid } from './ExploreGrid';
import { useInviteLink } from './useInviteLink';

/** Creators to look at (Marketplace V2): each block from real data only (D13). */

/** Three creators in a row; "More creators" are the next three. */
const ROW = 3;

/**
 * "Creators for you": the matched feed for a verified shop, else the open search. A niche
 * chip looks that niche up; the chips are the niches of the creators already here, so none
 * leads to an empty row.
 */
export function CreatorsForYou({ feed, matches, actions }: { feed: AsyncState<SellerFeedPage> | null; matches: Matches | null; actions: CreatorActions }) {
  const { t, locale } = useSession();
  const [niche, setNiche] = useState<string | null>(null);
  const cardEvents = useDiscoveryEvents(SELLER_CARD_EVENTS);
  const exploreEvents = useDiscoveryEvents(CREATOR_EVENTS);
  const matched = (feed?.data?.items ?? []).filter((item) => item.creator);
  // Not verified yet, or nothing matched so far: the creators everybody may look at.
  const open = !feed || (feed.data !== null && !matched.length) || (feed.error !== null && !feed.data);
  const found = useApi<Served & ExplorePage>(niche || open ? '/creators/explore' : null, { sort: 'recommended', limit: ROW, niche: niche ?? undefined });
  const all = useApi<Served & ExplorePage>(open && niche ? '/creators/explore' : null, { sort: 'recommended', limit: ROW });
  const niches = nichesOf([
    ...matched.map((item) => item.creator!),
    ...(matches?.items ?? []).map((item) => item.creator),
    ...(open ? ((niche ? all.data : found.data)?.items ?? []) : []),
  ]);
  const searching = Boolean(niche) || open;
  const waiting = searching ? !found.data && !found.error : !feed?.data && !feed?.error;
  if (open && !niche && found.data && !found.data.items.length) return null;

  const chip = (value: string | null, label: string) => (
    <button key={value ?? 'you'} type="button" className="mv-chip" aria-pressed={niche === value} onClick={() => setNiche(value)}>
      {label}
    </button>
  );
  return (
    <section className="mv-block" data-testid="home-creators" aria-busy={searching && found.refreshing}>
      <div className="mv-head">
        <h2>{t('mv.h.forYou')}</h2>
        {niches.length > 1 || niche ? (
          <div className="mv-chips mv-grow" role="group" aria-label={t('mv.h.forYou')}>
            {chip(null, t('mv.h.chip'))}
            {niches.map((value) => chip(value, categoryText(value, locale)))}
          </div>
        ) : null}
        <Link href="/creators/explore" className="mv-more">
          {t('mv.h.all')}
        </Link>
      </div>
      {searching && found.error ? <ErrorState error={found.error} onRetry={found.reload} /> : null}
      {waiting ? <CardSkeletons /> : null}
      {searching && found.data ? (
        found.data.items.length ? (
          <ExploreGrid page={found.data} actions={actions} events={exploreEvents} side />
        ) : (
          <p className="mv-soft">{t('mv.h.empty')}</p>
        )
      ) : null}
      {!searching && feed?.data ? (
        <div className="mv-cards mv-cards--side" data-testid="home-seller-feed">
          {matched.slice(0, ROW).map((item) => {
            const creator = fromFeed(item.creator!);
            const where = { surface: 'seller_home', request_id: feed.data!.request_id, position: item.position };
            const reason = item.why?.find((one) => one.code !== 'MATCH');
            return (
              <CreatorCardV2
                key={creator.handle}
                cardRef={cardEvents.watch(item.creator!.creator_tenant_id, where)}
                onOpen={() => cardEvents.track({ type: 'open', creator_tenant_id: item.creator!.creator_tenant_id, ...where })}
                subject={{ creator, where, listingId: item.invite_listing_id, saved: item.saved }}
                actions={actions}
                why={reason ? reasonText(reason, t as never, locale) : null}
              />
            );
          })}
        </div>
      ) : null}
    </section>
  );
}

/** Three creators who are not on this page yet. */
export function MoreCreators({ shown, skip, actions }: { shown: string[]; /** How many of the search's first are above. */ skip: number; actions: CreatorActions }) {
  const { t } = useSession();
  const events = useDiscoveryEvents(CREATOR_EVENTS);
  // Enough that three are left after the ones above.
  const page = useApi<Served & ExplorePage>('/creators/explore', { sort: 'recommended', limit: shown.length + skip + ROW });
  const items = (page.data?.items ?? []).slice(skip).filter((card) => !shown.includes(card.handle)).slice(0, ROW);
  if (!page.data) return page.error ? null : <CardSkeletons />;
  if (!items.length) return null;
  return (
    <section className="mv-block" data-testid="home-more">
      <div className="mv-head">
        <h2>{t('mv.h.more')}</h2>
        <Link href="/creators/explore?tab=search" className="mv-more">
          {t('mv.h.all')}
        </Link>
      </div>
      <ExploreGrid page={page.data} items={items} actions={actions} events={events} side />
    </section>
  );
}

/** "Know a good creator?": a creator who joins from the shop's link is fast-tracked. */
export function KnowCreator() {
  const { t } = useSession();
  const link = useInviteLink();
  return (
    <section className="mv-band" data-testid="invite-panel">
      <div className="mv-grow">
        <h2>{t('mv.h.know')}</h2>
        <p className="mv-soft">{t('mv.h.knowBody')}</p>
        {link.problem ? <ErrorState error={link.problem} /> : null}
        {link.url ? (
          <input
            className="input"
            readOnly
            value={link.url}
            aria-label={t('mv.h.know')}
            onFocus={(event) => event.currentTarget.select()}
            data-testid="invite-link"
          />
        ) : null}
      </div>
      <button type="button" className="mv-btn mv-btn--dark" disabled={link.busy} onClick={() => void link.copy()} data-testid="invite-make">
        {t(link.copied ? 'mv.h.copied' : 'mv.h.copy')}
      </button>
    </section>
  );
}
