'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import dynamic from 'next/dynamic';
import { useSearchParams } from 'next/navigation';
import { Suspense, useState, type FormEvent } from 'react';

import { OfferBanner } from '@/components/fees/OfferBanner';
import { Leaderboard } from '@/components/hire/Growth';
import { useDiscoveryEvents } from '@/components/market/useDiscoveryEvents';
import { ChannelCard, FoundingRail, InvitePanel, profileHref } from '@/components/network/CreatorCards';
import { CreatorTabs, creatorTab } from '@/components/network/CreatorTabs';
import { SellerFeed } from '@/components/market/SellerFeed';
import { PageHeader } from '@/components/shell';
import { Card, Chip, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { DealsNotOpen, FeatureGate } from '@/components/network/Access';
import { featureOpen, featureState } from '@/lib/features';
import type { SellerSurface } from '@/lib/seller-feed';
import { useShop } from '@/lib/shop';
import { api } from '@/lib/api';
import {
  count, FORMAT_CODES, formatName, money, platformName, termsLine, word,
} from '@/lib/channel';
import {
  EXPLORE_SORTS, exploreQuery, hasFilters, leadStat, MAX_COMPARE, NO_FILTERS, toggleCompare,
  type CompareCard, type ExploreCard, type ExploreFilters, type ExplorePage, type Shortlist,
} from '@/lib/hire-explore';
import { CREATOR_EVENTS, type Served } from '@/lib/hire-signals';
import type { StringKey } from '@/lib/i18n';
import { placementCopy } from '@/lib/placements';
import { ratingText } from '@/lib/market-trust';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

// Fees P1: the guide and its drawings load when a seller opens it.
const AdPlacementGuide = dynamic(
  () => import('@/components/hire/AdPlacementGuide').then((m) => m.AdPlacementGuide),
  { ssr: false, loading: () => <LoadingBlock rows={3} columns={2} /> },
);

const PLATFORMS = ['youtube', 'facebook_page', 'instagram', 'tiktok'];
/** The matched-feed tabs (they need creator deals open; Search and Shortlists do not). */
const FEED_TABS = new Set(['for_you', 'following', 'new', 'saved']);

/**
 * V6 WP-H1.4: the seller's Explore page (spec §3.2): filter, save, compare.
 * WP "Two personas" (B3): channel-style cards that open the creator's profile
 * in the app, the Founding creators rail, and while few creators are approved
 * the shop's invite link. Browsing needs no approval.
 * D9 (R2 F1), Analytics M1: Creators opens on the matched feed (For you · Following ·
 * New creators · Saved); `?tab=search` is Search all (this grid with its filters) and
 * `?tab=shortlists` the shortlists. The old Recommended tab folds into For you.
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
  const { t, locale } = useSession();
  const wanted = useSearchParams().get('tab');
  const [filters, setFilters] = useState<ExploreFilters>(NO_FILTERS);
  const [draft, setDraft] = useState<ExploreFilters>(NO_FILTERS);
  const [offset, setOffset] = useState(0);
  const [chosen, setChosen] = useState<string[]>([]);
  const [listId, setListId] = useState('');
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
  const page = useApi<Served & ExplorePage>(
    tab === 'search' && browse ? `/creators/explore?${exploreQuery(filters, offset)}` : null,
  );
  const events = useDiscoveryEvents(CREATOR_EVENTS);
  const lists = useApi<{ items: Shortlist[] }>(browse ? '/shortlists' : null);
  const compared = useApi<{ items: CompareCard[] }>(
    browse && tab === 'search' && chosen.length >= 2 ? `/creators/compare?ids=${chosen.map(encodeURIComponent).join(',')}` : null,
  );
  const categories = useApi<{ items: { slug: string; name_en: string; name_bn: string }[] }>('/market/categories');

  const set = (changes: Partial<ExploreFilters>) => setDraft((f) => ({ ...f, ...changes }));
  const active = lists.data?.items.find((l) => l.id === listId) ?? lists.data?.items[0];
  const saved = new Set((active?.items ?? []).map((i) => i.creator?.handle));

  function search(event: FormEvent) {
    event.preventDefault();
    setOffset(0);
    setFilters(draft);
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

  async function save(handle: string) {
    await run(async () => {
      // A first save makes the list and the item in one request (no race with its commit).
      const target = active
        ? await api.post<Shortlist>(`/shortlists/${active.id}/items`, { handle })
        : await api.post<Shortlist>('/shortlists', { name: t('hire.ex.lists'), handle });
      setListId(target.id);
    });
  }

  const advanced = page.data?.advanced_filters ?? false;
  return (
    <>
      <PageHeader title={t('hire.ex.title')} subtitle={t('hire.ex.subtitle')} />
      <CreatorTabs active={tab} saved={active?.items.length} />
      <div className="content">
        {error ? <ErrorState error={error} /> : null}
        <OfferBanner />
        <WhereAdsAppear />
        {permissions === null ? <LoadingBlock rows={4} columns={3} /> : null}
        {permissions !== null && (FEED_TABS.has(tab) ? !feedOpen : !browse) ? <DealsNotOpen /> : null}
        {FEED_TABS.has(tab) && feedOpen ? <SellerFeed key={tab} surface={tab as SellerSurface} /> : null}
        {tab === 'shortlists' && browse ? (
          <Shortlists
            lists={lists.data?.items ?? []}
            activeId={active?.id ?? ''}
            onPick={setListId}
            onRun={run}
          />
        ) : null}
        {tab === 'search' && browse ? (
          <>
            <FoundingRail />
            <Spotlight />
            <Card title={t('hire.ex.search')}>
              <form onSubmit={search} className="grid2">
                <label className="field">
                  <span className="field__label">{t('hire.ex.search')}</span>
                  <input value={draft.q} maxLength={80} onChange={(e) => set({ q: e.target.value })} />
                </label>
                <label className="field">
                  <span className="field__label">{t('hire.rc.platform')}</span>
                  <select value={draft.platform} onChange={(e) => set({ platform: e.target.value })}>
                    <option value="">{t('hire.ex.any')}</option>
                    {PLATFORMS.map((p) => <option key={p} value={p}>{platformName(p)}</option>)}
                  </select>
                </label>
                <label className="field">
                  <span className="field__label">{t('hire.ex.niche')}</span>
                  <select value={draft.niche} onChange={(e) => set({ niche: e.target.value })}>
                    <option value="">{t('hire.ex.any')}</option>
                    {(categories.data?.items ?? []).map((c) => (
                      <option key={c.slug} value={c.slug}>{locale === 'bn' ? c.name_bn : c.name_en}</option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span className="field__label">{t('hire.ex.sort')}</span>
                  <select value={draft.sort} onChange={(e) => set({ sort: e.target.value })}>
                    {EXPLORE_SORTS.map((s) => <option key={s} value={s}>{t(`hire.ex.sort.${s}`)}</option>)}
                  </select>
                </label>
                <label className="choice">
                  <input type="checkbox" checked={draft.verified} onChange={(e) => set({ verified: e.target.checked })} />{' '}
                  {t('hire.ex.verified')}
                </label>
                <label className="choice">
                  <input type="checkbox" checked={draft.available} onChange={(e) => set({ available: e.target.checked })} />{' '}
                  {t('hire.ex.available')}
                </label>
                {advanced ? (
                  <>
                    {([['min_followers', 'hire.ex.minFollowers'], ['min_median_views', 'hire.ex.minViews'], ['max_price', 'hire.ex.maxPrice']] as const).map(([key, label]) => (
                      <label key={key} className="field">
                        <span className="field__label">{t(label)}</span>
                        <input inputMode="numeric" value={draft[key]} onChange={(e) => set({ [key]: e.target.value })} />
                      </label>
                    ))}
                    <label className="field">
                      <span className="field__label">{t('hire.rc.format')}</span>
                      <select value={draft.format} onChange={(e) => set({ format: e.target.value })}>
                        <option value="">{t('hire.ex.any')}</option>
                        {FORMAT_CODES.map((f) => <option key={f} value={f}>{formatName(f, locale)}</option>)}
                      </select>
                    </label>
                  </>
                ) : null}
                <button className="btn btn--primary" type="submit">{t('common.search')}</button>
              </form>
            </Card>

            {chosen.length >= 2 && compared.data ? (
              <Compare items={compared.data.items} onClose={() => setChosen([])} />
            ) : null}

            {page.error ? <ErrorState error={page.error} onRetry={page.reload} /> : null}
            {!page.data && !page.error ? <LoadingBlock rows={4} columns={3} /> : null}
            {page.data && !page.data.items.length ? (
              hasFilters(filters) ? (
                <EmptyState
                  title={t('empty.noMatch')}
                  action={
                    <button
                      type="button"
                      className="btn btn--sm"
                      data-testid="explore-clear"
                      onClick={() => {
                        setFilters(NO_FILTERS);
                        setDraft(NO_FILTERS);
                        setOffset(0);
                      }}
                    >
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
              )
            ) : null}
            {page.data?.items.length ? (
              <>
                <p className="muted">{t('hire.ex.found', { n: count(page.data.total, locale) })}</p>
                <div className="netcards">
                  {page.data.items.map((c, index) => (
                    <div
                      key={c.handle}
                      ref={events.watch(c.handle, {
                        surface: 'explore', request_id: page.data?.request_id ?? '', position: offset + index + 1,
                      })}
                    >
                      <ChannelCard
                        card={c}
                        onOpen={() => events.track({ type: 'open', creator_handle: c.handle, surface: 'explore' })}
                        saved={saved.has(c.handle)}
                        onSave={() => void save(c.handle)}
                        extra={
                          <label className="choice">
                            <input
                              type="checkbox"
                              checked={chosen.includes(c.handle)}
                              disabled={!chosen.includes(c.handle) && chosen.length >= MAX_COMPARE}
                              onChange={() => setChosen((rows) => toggleCompare(rows, c.handle))}
                            />{' '}
                            {t('hire.ex.compare')}
                          </label>
                        }
                      />
                    </div>
                  ))}
                </div>
                {offset > 0 ? (
                  <button className="btn btn--ghost" type="button" onClick={() => setOffset(0)}>{t('hire.ex.first')}</button>
                ) : null}{' '}
                {page.data.next_offset !== null ? (
                  <button className="btn" type="button" onClick={() => setOffset(page.data!.next_offset!)}>{t('hire.ex.more')}</button>
                ) : null}
              </>
            ) : null}
          </>
        ) : null}
      </div>
    </>
  );
}

function Compare({ items, onClose }: { items: CompareCard[]; onClose: () => void }) {
  const { t, locale } = useSession();
  const rows: [StringKey, (c: CompareCard) => string][] = [
    ['hire.ex.price', (c) => (c.rate_from_paisa !== null ? money(c.rate_from_paisa, locale) : '—')],
    ['hire.ex.views', (c) => {
      const views = leadStat(c.stats)?.median_views;
      return views ? count(views, locale) : '—';
    }],
    ['hire.ex.followers', (c) => {
      const stat = leadStat(c.stats);
      return stat?.followers ? `${count(stat.followers, locale)} (${word(stat.source, locale)})` : '—';
    }],
    ['hire.ex.rating', (c) => (c.rating_avg && c.reviews ? `★ ${ratingText(c.rating_avg, locale)} (${count(c.reviews, locale)})` : '—')],
  ];
  return (
    <Card title={t('hire.ex.comparing')}>
      <div className="tablewrap" tabIndex={0}>
        <table className="table">
          <thead><tr><th />{items.map((c) => <th key={c.handle}>{c.display_name}</th>)}</tr></thead>
          <tbody>
            {rows.map(([label, value]) => (
              <tr key={label}><td>{t(label)}</td>{items.map((c) => <td key={c.handle}>{value(c)}</td>)}</tr>
            ))}
            <tr>
              <td>{t('hire.ex.packages')}</td>
              {items.map((c) => (
                <td key={c.handle}>
                  {c.packages.map((p) => <div key={p.id}>{formatName(p.format, locale)}: {termsLine(p.terms, locale)}</div>)}
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
      <button className="btn btn--ghost btn--sm" type="button" onClick={onClose}>{t('hire.ex.close')}</button>
    </Card>
  );
}

function Shortlists({
  lists, activeId, onPick, onRun,
}: {
  lists: Shortlist[];
  activeId: string;
  onPick: (id: string) => void;
  onRun: (work: () => Promise<unknown>) => Promise<void>;
}) {
  const { t } = useSession();
  const [name, setName] = useState('');
  const active = lists.find((l) => l.id === activeId);

  function create(event: FormEvent) {
    event.preventDefault();
    void onRun(async () => {
      const made = await api.post<Shortlist>('/shortlists', { name });
      onPick(made.id);
      setName('');
    });
  }

  return (
    <Card title={t('hire.ex.lists')}>
      {lists.length ? (
        <label className="field">
          <span className="field__label">{t('hire.ex.saveTo')}</span>
          <select value={activeId} onChange={(e) => onPick(e.target.value)}>
            {lists.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
          </select>
        </label>
      ) : null}
      {active?.items.map((item) => (
        <p key={item.id}>
          {item.creator ? `${item.creator.display_name} (@${item.creator.handle})` : t('hire.ex.gone')}{' '}
          <button
            className="btn btn--ghost btn--sm"
            type="button"
            onClick={() => void onRun(() => api.delete(`/shortlists/${active.id}/items/${item.id}`))}
          >
            {t('hire.ex.remove')}
          </button>
        </p>
      ))}
      <form onSubmit={create}>
        <label className="field">
          <span className="field__label">{t('hire.ex.newList')}</span>
          <input value={name} maxLength={80} required onChange={(e) => setName(e.target.value)} />
        </label>
        <button className="btn btn--sm" type="submit">{t('hire.ex.create')}</button>{' '}
        {active ? (
          <button className="btn btn--ghost btn--sm" type="button" onClick={() => void onRun(() => api.delete(`/shortlists/${active.id}`))}>
            {t('hire.ex.delete')}
          </button>
        ) : null}
      </form>
    </Card>
  );
}

/** Fees P1: "Where your ad appears", closed until asked for, on every Creators tab. */
function WhereAdsAppear() {
  const { locale } = useSession();
  const [open, setOpen] = useState(false);
  const c = placementCopy[locale];
  return (
    <details className="card" style={{ padding: 16 }} data-testid="where-ads-appear" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary style={{ cursor: 'pointer' }}>
        <strong>{c.title}</strong> <span className="card__hint">{c.lead}</span>
      </summary>
      {open ? (
        <div style={{ marginTop: 14 }}>
          <AdPlacementGuide />
        </div>
      ) : null}
    </details>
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
