'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense, useState, type FormEvent } from 'react';

import { OfferBanner } from '@/components/fees/OfferBanner';
import { Leaderboard } from '@/components/hire/Growth';
import { SellerFeed } from '@/components/market/SellerFeed';
import { useDiscoveryEvents } from '@/components/market/useDiscoveryEvents';
import { useCreatorActions, type CreatorActions } from '@/components/market-v2/actions';
import { CompareTray } from '@/components/market-v2/Compare';
import { CardSkeletons, CreatorCardV2 } from '@/components/market-v2/CreatorCardV2';
import { ChipsAndSort, FilterPanel, FormatTiles } from '@/components/market-v2/CreatorsTools';
import { ExploreGrid, type Comparing } from '@/components/market-v2/ExploreGrid';
import { Modal } from '@/components/market-v2/Modal';
import { SellerToday } from '@/components/market-v2/SellerToday';
import { useInviteLink } from '@/components/market-v2/useInviteLink';
import { DealsNotOpen, FeatureGate } from '@/components/network/Access';
import { FoundingRail, InvitePanel, profileHref } from '@/components/network/CreatorCards';
import { CreatorTabs, creatorTab } from '@/components/network/CreatorTabs';
import { PageHeader } from '@/components/shell';
import { Card, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { WhenNear } from '@/components/WhenNear';
import { api } from '@/lib/api';
import { count, money, word } from '@/lib/channel';
import { inDigits } from '@/lib/digits';
import { featureOpen, featureState } from '@/lib/features';
import {
  exploreQuery, hasFilters, MAX_COMPARE, NO_FILTERS, toggleCompare,
  type ExploreCard, type ExploreFilters, type ExplorePage, type Shortlist, type ShortlistItem,
} from '@/lib/hire-explore';
import { CREATOR_EVENTS, type Served } from '@/lib/hire-signals';
import type { ListingView } from '@/lib/market';
import { fromExplore, nichesOf, TILE_FORMATS, type CreatorModel, type TodayAnswer } from '@/lib/market-v2';
import { useMediaQuery } from '@/lib/prefs';
import type { SellerSurface } from '@/lib/seller-feed';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { useApi, type AsyncState } from '@/lib/useApi';

/** The matched-feed tabs (they need creator deals open; Search and Shortlists do not). */
const FEED_TABS = new Set(['for_you', 'following', 'new', 'saved']);
/** The first page as everybody gets it: the niches and "from" prices of the page come from it. */
const PLAIN = `/creators/explore?${exploreQuery(NO_FILTERS)}`;
/** Side by side a phone has room for three. */
const PHONE_COMPARE = 3;

/**
 * V6 WP-H1.4: the seller's Explore page (spec §3.2): filter, save, compare.
 * D9 (R2 F1), Analytics M1: Creators opens on the matched feed (For you · Following ·
 * New creators · Saved); `?tab=search` is Search all and `?tab=shortlists` the shortlists.
 * Browsing needs no approval.
 *
 * Marketplace V2: Today on top, then "What do you want made?", niches and order, and one
 * card for every creator, with Compare. On For you a niche, a filter or another order looks
 * among all creators; without one the matching decides.
 */
export default function ExplorePageView() {
  // D7: Explore's API is called only once /me says browsing is open.
  return (
    <FeatureGate feature="explore" title="nav.creators">
      <Suspense fallback={null}>
        <Explore />
      </Suspense>
    </FeatureGate>
  );
}

function Explore() {
  const { t } = useSession();
  const wanted = useSearchParams().get('tab');
  const [filters, setFilters] = useState<ExploreFilters>(NO_FILTERS);
  const [filtersOpen, setFiltersOpen] = useState(false);
  /** Counts "Clear filters": the open form starts over with it, whatever was typed there (QA-12). */
  const [cleared, setCleared] = useState(0);
  const [offset, setOffset] = useState(0);
  const [format, setFormat] = useState<string | null>(null);
  const [picked, setPicked] = useState<CreatorModel[]>([]);
  const [listId, setListId] = useState('');
  const [composing, setComposing] = useState(false);
  const [error, setError] = useState<unknown>(null);
  // U4 (D7): Explore's API needs network view (market.view or hire.manage), and the
  // matched feed needs creator deals open. Without them the page explains why,
  // and none of those APIs is called (no "Your role does not allow this").
  const { me, can, permissions } = useShop();
  // Looking around needs no verification (`seller_browse`), and `/me` hides market.view until then.
  const browse = can('market.view') || can('hire.manage') || featureOpen(me, 'explore');
  const feedOpen = featureState(me, 'deals') === 'OPEN' && can('market.view');
  // The feed needs a verified shop: until then Creators opens on the search, which does not.
  const tab = creatorTab(wanted ?? (permissions !== null && !feedOpen && browse ? 'search' : null));
  /** For you and Search all: Today, the tiles, the niches and the order. */
  const main = browse && (tab === 'search' || (tab === 'for_you' && feedOpen));
  const matching = tab === 'for_you' && filters.sort === NO_FILTERS.sort && !hasFilters(filters);

  const today = useApi<TodayAnswer>(main ? '/market/today' : null);
  const plain = useApi<Served & ExplorePage>(main ? PLAIN : null);
  const shownFormat = format ?? TILE_FORMATS[0];
  const path = `/creators/explore?${exploreQuery(filters, offset, shownFormat)}`;
  const found = useApi<Served & ExplorePage>(main && !matching && path !== PLAIN ? path : null);
  const page = path === PLAIN ? plain : found;
  const lists = useApi<{ items: Shortlist[] }>(browse ? '/shortlists' : null);
  const listings = useApi<{ items: ListingView[] }>(composing && feedOpen ? '/market/listings' : null);
  const actions = useCreatorActions({ lists: lists.data?.items, onListsChanged: lists.reload });
  const link = useInviteLink();
  const max = useMediaQuery('(max-width: 899px)') ? PHONE_COMPARE : MAX_COMPARE;
  const compare: Comparing = {
    has: (handle) => picked.some((c) => c.handle === handle),
    full: picked.length >= max,
    toggle: (creator) => setPicked((rows) => toggleCompare(rows, creator, max)),
  };
  const active = lists.data?.items.find((l) => l.id === listId) ?? lists.data?.items[0];

  function change(changes: Partial<ExploreFilters>) {
    setOffset(0);
    setFilters((f) => ({ ...f, ...changes }));
  }

  async function run(work: () => Promise<unknown>) {
    setError(null);
    try {
      await work();
      lists.reload();
    } catch (caught) {
      setError(caught);
    }
  }

  return (
    <>
      <PageHeader
        title={t('mv.x.title')}
        subtitle={t('mv.x.sub')}
        actions={
          browse ? (
            <button type="button" className="btn" disabled={link.busy} onClick={() => void link.copy()} data-testid="invite-by-link">
              {t(link.copied ? 'mv.h.copied' : 'mv.x.link')}
            </button>
          ) : undefined
        }
      />
      <CreatorTabs active={tab} saved={active?.items.length} />
      <div className="content stack">
        <div className="mv-page">
          {error || link.problem ? <ErrorState error={error ?? link.problem} /> : null}
          {link.url && !link.copied ? (
            <input className="input" readOnly value={link.url} aria-label={t('mv.x.link')} onFocus={(event) => event.currentTarget.select()} />
          ) : null}
          <OfferBanner />
          {permissions === null ? <LoadingBlock rows={4} columns={3} /> : null}
          {permissions !== null && (FEED_TABS.has(tab) ? !feedOpen : !browse) ? <DealsNotOpen /> : null}
          {main ? (
            <>
              <SellerToday
                today={today}
                title={t('mv.today.explore')}
                actions={actions}
                listings={listings.data?.items ?? null}
                onAttachNeeded={() => setComposing(true)}
              />
              <FormatTiles prices={plain.data?.format_prices} shown={shownFormat} onPick={(next) => setFormat(next === format ? null : next)} niche={filters.niche} />
              <ChipsAndSort
                niches={nichesOf(plain.data?.items ?? [])}
                filters={filters}
                filtersOpen={filtersOpen}
                onFilters={() => setFiltersOpen(!filtersOpen)}
                onChange={change}
              />
              {filtersOpen ? (
                <FilterPanel key={`${cleared}:${filters.niche}`} filters={filters} advanced={plain.data?.advanced_filters ?? false} onApply={change} />
              ) : null}
            </>
          ) : null}
          {FEED_TABS.has(tab) && feedOpen && (tab !== 'for_you' || matching) ? (
            <SellerFeed key={tab} surface={tab as SellerSurface} actions={actions} format={format} compare={compare} />
          ) : null}
          {main && !matching ? (
            <Found
              page={page}
              offset={offset}
              onOffset={setOffset}
              filtered={hasFilters(filters)}
              onClear={() => {
                // The order of the cards is not a filter: it stays as the seller chose it.
                change({ ...NO_FILTERS, sort: filters.sort });
                setCleared((n) => n + 1);
              }}
              actions={actions}
              format={format ?? (filters.sort === 'lowest_price' ? shownFormat : null)}
              compare={compare}
            />
          ) : null}
          {tab === 'shortlists' && browse ? (
            <Shortlists lists={lists.data?.items ?? []} activeId={active?.id ?? ''} onPick={setListId} onRun={run} actions={actions} compare={compare} />
          ) : null}
          {tab === 'search' && browse ? (
            <WhenNear>
              <FoundingRail showInvite={false} />
              <Spotlight />
            </WhenNear>
          ) : null}
          {main && feedOpen ? (
            <section className="mv-band mv-band--plain">
              <div className="mv-grow">
                <h2>{t('mv.x.none')}</h2>
                <p className="mv-soft">{t('mv.x.noneBody')}</p>
              </div>
              <Link href="/creators/deals/new" className="mv-btn mv-btn--main">
                {t('mv.x.post')}
              </Link>
            </section>
          ) : null}
          <CompareTray picked={picked} format={format} actions={actions} onClear={() => setPicked([])} />
        </div>
        {actions.dialog}
      </div>
    </>
  );
}

/** What the search found, a page at a time. */
function Found({
  page,
  offset,
  onOffset,
  filtered,
  onClear,
  actions,
  format,
  compare,
}: {
  page: AsyncState<Served & ExplorePage>;
  offset: number;
  onOffset: (offset: number) => void;
  filtered: boolean;
  onClear: () => void;
  actions: CreatorActions;
  format: string | null;
  compare: Comparing;
}) {
  const { t, locale } = useSession();
  const events = useDiscoveryEvents(CREATOR_EVENTS);
  if (page.error && !page.data) return <ErrorState error={page.error} onRetry={page.reload} />;
  const answer = page.data;
  if (!answer) return <CardSkeletons n={6} />;
  if (!answer.items.length) {
    return filtered ? (
      <EmptyState
        title={t('empty.noMatch')}
        action={
          <button type="button" className="btn btn--sm" data-testid="explore-clear" onClick={onClear}>
            {t('empty.clear')}
          </button>
        }
      />
    ) : (
      // D9: launch day. Zero results are real (real shops never see test creators).
      <div className="form" data-testid="explore-joining">
        <EmptyState title={t('empty.joining')} hint={t('empty.joiningBody')} />
        <InvitePanel />
      </div>
    );
  }
  return (
    <section className="mv-block" aria-busy={page.refreshing} data-testid="explore-found">
      <p className="mv-soft" role="status">
        {t('hire.ex.found', { n: count(answer.total, locale) })}
      </p>
      <ExploreGrid page={answer} offset={offset} actions={actions} events={events} format={format} compare={compare} quote />
      {offset > 0 || answer.next_offset !== null ? (
        <div className="mv-row">
          {offset > 0 ? (
            <button className="mv-btn" type="button" onClick={() => onOffset(0)}>
              {t('hire.ex.first')}
            </button>
          ) : null}
          {answer.next_offset !== null ? (
            <button className="mv-btn" type="button" onClick={() => onOffset(answer.next_offset ?? 0)}>
              {t('hire.ex.more')}
            </button>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

function Shortlists({
  lists, activeId, onPick, onRun, actions, compare,
}: {
  lists: Shortlist[];
  activeId: string;
  onPick: (id: string) => void;
  onRun: (work: () => Promise<unknown>) => Promise<void>;
  actions: CreatorActions;
  compare: Comparing;
}) {
  const { t, locale } = useSession();
  const [name, setName] = useState('');
  const [deleting, setDeleting] = useState(false);
  const active = lists.find((l) => l.id === activeId);

  function create(event: FormEvent) {
    event.preventDefault();
    void onRun(async () => {
      const made = await api.post<Shortlist>('/shortlists', { name });
      onPick(made.id);
      setName('');
    });
  }

  const remove = (item: ShortlistItem) =>
    active ? (
      <button className="mv-link" type="button" onClick={() => void actions.removeFromList(active, item)}>
        {t('mv.l.removeFrom', { list: active.name })}
      </button>
    ) : null;

  return (
    <>
      <Card title={t('hire.ex.lists')}>
        {lists.length ? (
          <label className="field">
            <span className="field__label">{t('hire.ex.saveTo')}</span>
            <select value={activeId} onChange={(e) => onPick(e.target.value)}>
              {lists.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
            </select>
          </label>
        ) : null}
        <form onSubmit={create}>
          <label className="field">
            <span className="field__label">{t('hire.ex.newList')}</span>
            <input value={name} maxLength={80} required onChange={(e) => setName(e.target.value)} />
          </label>
          <button className="btn btn--sm" type="submit">{t('hire.ex.create')}</button>{' '}
          {active ? (
            <button className="btn btn--ghost btn--sm" type="button" onClick={() => setDeleting(true)}>
              {t('hire.ex.delete')}
            </button>
          ) : null}
        </form>
      </Card>
      {active?.items.length ? (
        <div className="mv-cards">
          {active.items.map((item) => {
            if (!item.creator) {
              return (
                <div key={item.id} className="mv-card mv-gone">
                  <span className="mv-soft">{t('hire.ex.gone')}</span>
                  {actions.problem(item.id) ? <ErrorState error={actions.problem(item.id)} /> : null}
                  {remove(item)}
                </div>
              );
            }
            const creator = fromExplore(item.creator);
            return (
              <CreatorCardV2
                key={item.id}
                subject={{ creator, list: active }}
                actions={actions}
                compare={{ on: compare.has(creator.handle), full: compare.full, toggle: () => compare.toggle(creator) }}
                footer={remove(item)}
              />
            );
          })}
        </div>
      ) : null}
      {deleting && active ? (
        <Modal label={t('mv.l.deleteTitle', { list: active.name })} className="mv-sheet" onClose={() => setDeleting(false)}>
          <div className="mv-sheet__box" data-testid="shortlist-delete">
            <h2>{t('mv.l.deleteTitle', { list: active.name })}</h2>
            <p className="mv-soft">{active.items.length ? t('mv.l.deleteBody', { n: inDigits(active.items.length, locale) }) : t('mv.l.deleteEmpty')}</p>
            <button
              type="button"
              className="mv-btn mv-btn--main"
              onClick={() => {
                setDeleting(false);
                void onRun(() => api.delete(`/shortlists/${active.id}`));
              }}
            >
              {t('hire.ex.delete')}
            </button>
            <button type="button" className="mv-btn" data-focus onClick={() => setDeleting(false)}>
              {t('mv.cancel')}
            </button>
          </div>
        </Modal>
      ) : null}
    </>
  );
}

/** H4: this week's rising creators (a new order every Dhaka week) and the boards. */
function Spotlight() {
  const { t, locale } = useSession();
  const rail = useApi<Served & { week: string; items: ExploreCard[] }>('/creators/spotlight');
  const events = useDiscoveryEvents(CREATOR_EVENTS);
  const [boards, setBoards] = useState(false);
  return (
    <>
      {rail.data?.items.length ? (
        <Card title={t('hire.g.spotlight')} hint={t('hire.g.spotlightHint')}>
          <div className="toolbar">
            {rail.data.items.map((c, index) => (
              <a
                key={c.handle} className="chip chip--good" href={profileHref(c.handle)}
                ref={events.watch(c.handle, {
                  surface: 'spotlight', request_id: rail.data?.request_id ?? '', position: index + 1,
                })}
                onClick={() => events.track({ type: 'open', creator_handle: c.handle, surface: 'spotlight' })}
              >
                {c.display_name} @{c.handle}
                {c.rate_from_paisa !== null ? ` · ${word('from', locale, { price: money(c.rate_from_paisa, locale) })}` : ''}
              </a>
            ))}
          </div>
        </Card>
      ) : null}
      <button type="button" className="btn btn--sm" onClick={() => setBoards((v) => !v)}>{t('hire.g.boards')}</button>
      {boards ? <Leaderboard /> : null}
    </>
  );
}
