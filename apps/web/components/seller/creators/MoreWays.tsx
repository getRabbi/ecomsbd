'use client';

import dynamic from 'next/dynamic';
import Link from 'next/link';
import { useState, type ReactNode } from 'react';

import { Leaderboard } from '@/components/hire/Growth';
import type { CreatorActions } from '@/components/market-v2/actions';
import { BudgetFinder } from '@/components/market-v2/BudgetFinder';
import { MatchDeck } from '@/components/market-v2/MatchDeck';
import { SellerToday } from '@/components/market-v2/SellerToday';
import { SoldVideos } from '@/components/market-v2/SoldVideos';
import { Holding, useSums } from '@/components/studio/parts';
import type { ExploreCard } from '@/lib/hire-explore';
import type { Served } from '@/lib/hire-signals';
import type { ListingView } from '@/lib/market';
import type { TodayAnswer } from '@/lib/market-v2';
import { placementCopy } from '@/lib/placements';
import { SELL } from '@/lib/seller-find';
import { useApi } from '@/lib/useApi';

import type { View } from './FindCard';
import { Cards } from './Found';

// Fees P1: the guide and its drawings load when a seller opens it.
const AdPlacementGuide = dynamic(() => import('@/components/hire/AdPlacementGuide').then((m) => m.AdPlacementGuide), { ssr: false, loading: () => <Holding height={200} /> });

/** One closed door: what is behind it is read when it is opened. */
function Door({ title, hint, testId, children }: { title: string; hint: string; testId: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <details className="sl-door" onToggle={(event) => setOpen(event.currentTarget.open)} data-testid={testId}>
      <summary>
        <span>
          <b>{title}</b>
          <small>{hint}</small>
        </span>
      </summary>
      {open ? <div className="sf-block">{children}</div> : null}
    </details>
  );
}

/**
 * Under the list: the other ways to a creator, each closed until it is asked for. What costs
 * money to order (a budget, a brief, where an ad appears) belongs to the paid goals (D8, D9).
 */
export function MoreWays({ deals, view, actions }: { /** Creator sales are open for this shop. */ deals: boolean; view: View; actions: CreatorActions }) {
  const { t, locale } = useSums();
  const paid = view.goal !== SELL;
  return (
    <section className="sf-card sl-ways" data-testid="more-ways">
      <div className="sf-head">
        <h2>{t('s.find.ways')}</h2>
      </div>
      {paid ? (
        <>
          <Door title={t('mv.b.title')} hint={t('s.find.way.budget')} testId="way-budget">
            <BudgetFinder />
          </Door>
          <Link className="sl-door sl-door--link" href="/creators/campaigns/new" data-testid="way-brief">
            <span>
              <b>{t('s.find.way.brief')}</b>
              <small>{t('s.work.briefsHint')}</small>
            </span>
          </Link>
          <Door title={placementCopy[locale].title} hint={t('s.find.way.ads')} testId="where-ads-appear">
            <p className="sf-soft">{placementCopy[locale].lead}</p>
            <AdPlacementGuide />
          </Door>
        </>
      ) : null}
      {deals ? (
        <>
          <Door title={t('s.find.way.matches')} hint={t('s.find.way.matchesHint')} testId="way-matches">
            <Matches actions={actions} priced={paid} />
          </Door>
          <Door title={t('mv.s.title')} hint={t('mv.s.sub')} testId="way-sold">
            <Sold />
          </Door>
          <Link className="sl-door sl-door--link" href="/creators/deals/new" data-testid="way-post">
            <span>
              <b>{t('s.work.post')}</b>
              <small>{t('mv.x.noneBody')}</small>
            </span>
          </Link>
        </>
      ) : null}
      <Door title={t('s.find.way.today')} hint={t('s.find.way.todayHint')} testId="way-today">
        <Today actions={actions} deals={deals} />
      </Door>
      <Door title={t('hire.g.spotlight')} hint={t('hire.g.spotlightHint')} testId="way-rising">
        <Rail path="/creators/spotlight" view={view} actions={actions} />
      </Door>
      <Door title={t('net.founding')} hint={t('net.foundingHint')} testId="way-founding">
        <Rail path="/network/founding" view={view} actions={actions} />
      </Door>
      <Door title={t('hire.g.boards')} hint={t('hire.g.boardsHint')} testId="way-boards">
        <Leaderboard />
      </Door>
    </section>
  );
}

function Empty() {
  const { t } = useSums();
  return <p className="sf-soft">{t('s.find.way.none')}</p>;
}

function Matches({ actions, priced }: { actions: CreatorActions; priced: boolean }) {
  const today = useApi<TodayAnswer>('/market/today');
  if (!today.data) return today.error ? <Empty /> : <Holding height={300} />;
  return today.data.matches?.items.length ? <MatchDeck matches={today.data.matches} actions={actions} priced={priced} /> : <Empty />;
}

function Sold() {
  const today = useApi<TodayAnswer>('/market/today');
  if (!today.data) return today.error ? <Empty /> : <Holding height={240} />;
  return today.data.sold?.length ? <SoldVideos items={today.data.sold} /> : <Empty />;
}

function Today({ actions, deals }: { actions: CreatorActions; deals: boolean }) {
  const { t } = useSums();
  const today = useApi<TodayAnswer>('/market/today');
  const [composing, setComposing] = useState(false);
  const listings = useApi<{ items: ListingView[] }>(composing && deals ? '/market/listings' : null);
  if (!today.data) return today.error ? <Empty /> : <Holding height={240} />;
  return <SellerToday today={today} title={t('mv.today.explore')} actions={actions} listings={listings.data?.items ?? null} onAttachNeeded={() => setComposing(true)} />;
}

/** This week's rising creators (a new order every Dhaka week), and the first ones who joined. */
function Rail({ path, view, actions }: { path: '/creators/spotlight' | '/network/founding'; view: View; actions: CreatorActions }) {
  const rail = useApi<Served & { items: ExploreCard[] }>(path);
  if (!rail.data) return rail.error ? <Empty /> : <Holding height={400} />;
  if (!rail.data.items.length) return <Empty />;
  return <Cards page={rail.data} items={rail.data.items.map((card) => ({ ...card, reasons: card.reasons ?? [] }))} surface={path === '/creators/spotlight' ? 'spotlight' : null} view={view} actions={actions} />;
}
