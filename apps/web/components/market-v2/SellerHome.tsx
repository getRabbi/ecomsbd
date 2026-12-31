'use client';

// This screen's strings load with it.
import '@/lib/network-screen-register';
import '@/lib/market-v2-register';
import './market-v2.css';
import Link from 'next/link';
import { useState } from 'react';

import { useDiscoveryEvents } from '@/components/market/useDiscoveryEvents';
import { Icon, type IconName } from '@/components/icons';
import { ErrorState, LoadingBlock } from '@/components/ui';
import { percent } from '@/lib/channel';
import { inDigits } from '@/lib/digits';
import type { ExplorePage } from '@/lib/hire-explore';
import { CREATOR_EVENTS, type Served } from '@/lib/hire-signals';
import type { StringKey } from '@/lib/i18n';
import { earnFromTerms } from '@/lib/listings';
import type { ListingView } from '@/lib/market';
import type { MoneySummary } from '@/lib/market-money';
import { firstName, fromFeed, nichesOf, type Matches } from '@/lib/market-v2';
import { formatPaisa } from '@/lib/money';
import type { NetLocale } from '@/lib/network';
import { reasonText, SELLER_CARD_EVENTS, type SellerFeedPage } from '@/lib/seller-feed';
import { barHeights, needsToday, type HomeCounts, type Need, type NeedKey, type SellerOverview } from '@/lib/seller-overview';
import { useSession } from '@/lib/session';
import { type AsyncState, useApi } from '@/lib/useApi';
import { categoryText } from '@/lib/words';

import { MessageButton, type CreatorActions } from './actions';
import { CardSkeletons, CreatorCardV2 } from './CreatorCardV2';
import { ExploreGrid } from './ExploreGrid';
import { Photo } from './Face';
import { useInviteLink } from './useInviteLink';

/** Seller Home of Marketplace V2: each block from real data only (D13). */

/** Three creators in a row; "More creators" are the next three. */
const ROW = 3;

const NEEDS: Record<NeedKey, { label: StringKey; action: StringKey; icon: IconName }> = {
  ship: { label: 'sh.need.ship', action: 'sh.need.shipCta', icon: 'couriers' },
  check: { label: 'sh.need.check', action: 'sh.need.checkCta', icon: 'orders' },
  requests: { label: 'sh.need.requests', action: 'sh.need.requestsCta', icon: 'user' },
  statement: { label: 'sh.need.statement', action: 'sh.need.statementCta', icon: 'money' },
  messages: { label: 'sh.need.messages', action: 'sh.need.messagesCta', icon: 'messaging' },
  reviews: { label: 'trust.toWrite', action: 'trust.toWriteCta', icon: 'star' },
};

/** The open jobs of today, the first to do first. */
export function openNeeds(counts: HomeCounts | null, money: MoneySummary | null, toReview: number | undefined): Need[] {
  return needsToday({
    toCheck: counts?.to_check,
    toShip: counts?.to_ship ?? 0,
    requests: counts?.requests ?? 0,
    statementsDue: (money?.statements.OPEN?.count ?? 0) + (money?.statements.OVERDUE?.count ?? 0),
    unread: counts?.unread ?? 0,
    toReview,
  });
}

/** The one line under the greeting: the first thing that waits, with its button. */
export function FirstNeed({ need }: { need: Need }) {
  const { t } = useSession();
  return (
    <span data-testid="home-first-need">
      {t(NEEDS[need.key].label, { n: need.count })}.{' '}
      <Link href={need.href} className="mv-more">
        {t(NEEDS[need.key].action)}
      </Link>
    </span>
  );
}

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

/** "Today in your shop": invited, applied, working together, then one row per open job. */
export function ShopToday({ counts, needs }: { counts: AsyncState<HomeCounts>; needs: Need[] }) {
  const { t, locale } = useSession();
  const n = counts.data;
  const boxes: [StringKey, number | undefined, string][] = [
    ['mv.h.invited', n?.invites, '/creators/work?tab=requests'],
    ['mv.h.applied', n?.requests, '/creators/work?tab=requests'],
    ['mv.h.agreed', n?.creators, '/creators/work?tab=products&show=creators'],
  ];
  // Three zeros say nothing; an older API leaves a number out.
  const known = boxes.filter(([, value]) => value !== undefined);
  return (
    <section className="mv-panel" data-testid="home-needs">
      <h2>{t('mv.h.shop')}</h2>
      {counts.error && !n ? <ErrorState error={counts.error} onRetry={counts.reload} /> : null}
      {!n && !counts.error ? <LoadingBlock rows={3} columns={2} /> : null}
      {known.some(([, value]) => value) ? (
        <div className="mv-boxes">
          {known.map(([label, value, href]) => (
            <Link key={label} href={href} data-on={(label === 'mv.h.applied' && Boolean(value)) || undefined}>
              <b>{inDigits(value ?? 0, locale)}</b>
              <span>{t(label)}</span>
            </Link>
          ))}
        </div>
      ) : null}
      {n && !needs.length ? (
        <p className="mv-soft">
          <b>{t('sh.caughtUp')}.</b> {t('sh.caughtUpHint')}
        </p>
      ) : null}
      {needs.map((need, i) => (
        <div key={need.key} className="mv-listing">
          <span className="mv-need" aria-hidden="true">
            <Icon name={NEEDS[need.key].icon} size={20} />
          </span>
          <b className="mv-grow">{t(NEEDS[need.key].label, { n: need.count })}</b>
          <Link href={need.href} className={i ? 'mv-btn' : 'mv-btn mv-btn--main'}>
            {t(NEEDS[need.key].action)}
          </Link>
        </div>
      ))}
    </section>
  );
}

/** "Creators brought you": the last seven days, the bars, and the best of them. */
export function BroughtYou({ overview, actions }: { overview: AsyncState<SellerOverview>; actions: CreatorActions }) {
  const { t, locale } = useSession();
  const data = overview.data;
  const heights = data ? barHeights(data.series) : [];
  const number = (value: number) => inDigits(value, locale);
  const best = data?.best?.handle ? { handle: data.best.handle, name: data.best.name || data.best.handle } : null;
  const problem = best && actions.problem(best.handle);
  return (
    <section className="mv-panel" data-testid="home-overview">
      <div className="mv-head">
        <h2>{t('mv.h.brought')}</h2>
        <Link href="/analytics?days=7" className="mv-more" data-testid="home-analytics-link">
          {t('sh.days7')}
        </Link>
      </div>
      {overview.error && !data ? <ErrorState error={overview.error} onRetry={overview.reload} /> : null}
      {!data && !overview.error ? (
        <div data-testid="home-overview-skeleton">
          <LoadingBlock rows={4} columns={3} />
        </div>
      ) : null}
      {data && !data.current.orders ? <p className="mv-soft">{t('sh.noOrdersYet')}</p> : null}
      {data?.current.orders ? (
        <>
          <div className="mv-week">
            <span className="mv-week__sum">
              <b>{number(data.current.orders)}</b> {t('mv.h.orders', { n: data.current.orders })}
            </span>
            <span className="mv-week__bars" role="img" aria-label={t('sh.barsLabel', { n: data.current.orders })}>
              {data.series.map((point, i) => (
                <span key={point.start} style={{ height: `${heights[i] ?? 0}%` }} />
              ))}
            </span>
          </div>
          <div className="mv-three">
            <span>
              <b>{number(data.current.delivered)}</b>
              {t('mv.h.delivered')}
            </span>
            {data.current.delivery_rate_bps === null ? null : (
              <span>
                <b>{percent(data.current.delivery_rate_bps, locale as NetLocale)}</b>
                {t('mv.h.rate')}
              </span>
            )}
            <span>
              <b>{formatPaisa(data.to_pay_paisa, { locale })}</b>
              {t('mv.h.toPay')}
            </span>
          </div>
        </>
      ) : null}
      {data?.best ? (
        <div className="mv-best-row" data-testid="home-best">
          <span className="mv-thumb">
            <Photo name={data.best.name || (data.best.handle ?? '?')} url={null} />
          </span>
          <span className="mv-grow">
            <b>{t('mv.h.best', { name: data.best.name ? firstName(data.best.name) : `@${data.best.handle ?? ''}`, days: data.days })}</b>
            <span>{t('mv.h.bestOrders', { n: data.best.orders })}</span>
          </span>
          {best ? (
            <MessageButton creator={best} actions={actions} label={t('mv.h.thanks')} testId="home-thanks" />
          ) : (
            <Link href="/creators/inbox" className="mv-btn">
              {t('mv.h.thanks')}
            </Link>
          )}
        </div>
      ) : null}
      {problem ? <ErrorState error={problem} /> : null}
    </section>
  );
}

/** Live listings first, three of them; what a creator earns per delivered order. */
export function YourListings({ listings }: { listings: AsyncState<{ items: ListingView[] }> }) {
  const { t, locale } = useSession();
  const rank = (item: ListingView) => ['ACTIVE', 'PENDING_REVIEW', 'REJECTED', 'DRAFT', 'PAUSED'].indexOf(item.status);
  const rows = (listings.data?.items ?? []).filter((item) => item.status !== 'ENDED').sort((a, b) => rank(a) - rank(b));
  return (
    <section className="mv-panel" data-testid="home-listings">
      <div className="mv-head">
        <h2>{t('mv.h.listings')}</h2>
        <Link href="/creators/work?tab=products" className="mv-more">
          {t('mv.h.seeAll')}
        </Link>
      </div>
      {listings.error && !listings.data ? <ErrorState error={listings.error} onRetry={listings.reload} /> : null}
      {!listings.data && !listings.error ? <LoadingBlock rows={3} columns={2} /> : null}
      {listings.data && !rows.length ? (
        <>
          <p className="mv-soft">{t('mv.h.noListings')}</p>
          <Link href="/creators/deals/new" className="mv-btn">
            {t('mv.x.post')}
          </Link>
        </>
      ) : null}
      {rows.slice(0, ROW).map((item) => {
        const title = (locale === 'bn' && item.title_bn) || item.title_en;
        const pay = earnFromTerms(item.terms, item.display_price_paisa);
        return (
          <Link key={item.id} href={`/creators/deals/${item.id}`} className="mv-listing">
            <span className="mv-thumb">
              <Photo name={title} url={item.image_urls[0] ?? null} niche={item.category} />
            </span>
            <span className="mv-grow">
              <b>{title}</b>
              <span>{t(`mkt.status.${item.status}` as StringKey)}</span>
            </span>
            {pay ? (
              <span className="mv-listing__pay">
                <b>{formatPaisa(pay, { locale })}</b>
                <span>{t('mv.h.perDelivery')}</span>
              </span>
            ) : null}
          </Link>
        );
      })}
    </section>
  );
}

interface WorkstationDay {
  orders_today: number;
  delivered_today: number;
  cod_outstanding_paisa: number;
}

/** D2 (network-first): the only Workstation part on Home; the page draws it for a shop that uses it. */
export function WorkstationToday() {
  const { t, locale } = useSession();
  const today = useApi<WorkstationDay>('/analytics/today');
  if (!today.data) return null;
  const day = today.data;
  const numbers: [StringKey, string][] = [
    ['ws.ordersToday', inDigits(day.orders_today, locale)],
    ['ws.deliveredToday', inDigits(day.delivered_today, locale)],
    ['ws.codOutstanding', formatPaisa(day.cod_outstanding_paisa, { locale })],
  ];
  return (
    <section className="mv-panel" data-testid="ws-strip">
      <h2>{t('ws.todayTitle')}</h2>
      <div className="mv-three">
        {numbers.map(([label, value]) => (
          <span key={label}>
            <b>{value}</b>
            {t(label)}
          </span>
        ))}
      </div>
      <Link href="/dashboard" className="mv-btn mv-btn--navy" style={{ marginTop: 'auto' }} data-testid="ws-strip-open">
        {t('ws.open')}
      </Link>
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
