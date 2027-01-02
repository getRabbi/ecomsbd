'use client';

import Link from 'next/link';
import { useState, type FormEvent, type ReactNode } from 'react';

import { Modal } from '@/components/market-v2/Modal';
import { Card, Chip, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import {
  chipText,
  dealHref,
  HIDE_REASONS,
  queryHash,
  type DiscoveryItem,
  type DiscoveryPage,
  type FeedPosition,
  type FeedSurface,
  type FollowView,
  type HideReason,
  type Preferences,
} from '@/lib/discovery';
import { toBnDigits } from '@/lib/digits';
import type { StringKey } from '@/lib/i18n';
import { EARN_STEPS, NO_DEAL_FILTERS, cardDiscountPct, cardEarnPaisa, filterDeals, type DealFilters } from '@/lib/listings';
import { withLoader } from '@/lib/logo-loader';
import type { Terms } from '@/lib/market';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';
import type { Completeness } from '@/lib/seller-feed';
import { emptyAction, emptyWords, type EmptyGo } from '@/lib/feed-empty';
import { MATCH_HREF, type MatchKey } from '@/lib/standing';
import { codeText } from '@/lib/words';

import { useDiscoveryEvents } from './useDiscoveryEvents';

type View = FeedSurface | 'search' | 'saved' | 'paid_work';

/** M1: the creator's Opportunities tabs. */
const CREATOR_TABS: readonly Exclude<View, 'search'>[] = ['for_you', 'following', 'new', 'paid_work', 'saved'];

/** M2: a shop carousel or a paid-work card blended into the feed. */
interface ShopCardView {
  seller_tenant_id: string;
  slug: string | null;
  name: string;
  category: string;
  live_deals: number;
  logo_url: string | null;
}
type FeedEntry = DiscoveryItem & {
  item_kind?: 'listing' | 'new_from_followed' | 'shop' | 'paid_work';
  shops?: ShopCardView[];
  state?: 'OPEN' | 'EARLY_ACCESS';
  briefs?: { campaign_id: string; title: string }[];
};
type FeedPage = Omit<DiscoveryPage, 'items'> & {
  items: FeedEntry[];
  followers?: number;
  completeness?: Completeness;
  /** Why the first page has no deal (absent from an older API). */
  empty_reason?: string;
};

/**
 * The Studio feed (V5 §4.9, WP-M5.8): For you, Trending, New and Following,
 * ranked by the discovery engine, plus search (English, Bangla, Banglish) and
 * saved deals. Every card says why it is there (reason chips), can be saved
 * or hidden with a reason, and counts an impression once it has been at least
 * half visible for a second.
 */
export function StudioFeed({ paidWork, tab }: { paidWork?: ReactNode; /** From the address (`?tab=`). */ tab?: string | null } = {}) {
  const { t } = useSession();
  const [view, setView] = useState<View>(CREATOR_TABS.find((key) => key === tab) ?? 'for_you');
  const [query, setQuery] = useState('');
  const [submitted, setSubmitted] = useState('');
  const events = useDiscoveryEvents();

  function search(event: FormEvent) {
    event.preventDefault();
    const text = query.trim();
    if (!text) return;
    setSubmitted(text);
    setView('search');
    events.track({ type: 'search', query_hash: queryHash(text), surface: 'search' });
  }

  return (
    <>
      <form onSubmit={search} role="search" className="sf-search">
        <input
          className="input"
          type="search"
          value={query}
          maxLength={120}
          placeholder={t('disc.searchHint')}
          aria-label={t('disc.search')}
          onChange={(event) => setQuery(event.target.value)}
        />
        <button type="submit" className="btn">
          {t('disc.search')}
        </button>
        {view === 'search' ? (
          <button
            type="button"
            className="btn btn--ghost"
            onClick={() => {
              setQuery('');
              setView('for_you');
            }}
          >
            {t('disc.searchClear')}
          </button>
        ) : null}
      </form>
      <div className="sf-feedtabs" role="tablist" aria-label={t('deal.feed.title')}>
        {CREATOR_TABS.map((surface) => (
          <button
            key={surface}
            type="button"
            role="tab"
            aria-selected={view === surface}
            className={`btn btn--sm${view === surface ? ' btn--primary' : ''}`}
            onClick={() => setView(surface)}
          >
            {surface === 'saved' ? t('disc.savedTitle') : surface === 'paid_work' ? t('cf.tab.paid_work') : t(`disc.tab.${surface}`)}
          </button>
        ))}
      </div>
      {view === 'paid_work' ? (
        <div data-testid="paid-work-tab">{paidWork ?? <PaidWorkCard state="EARLY_ACCESS" briefs={[]} where={null} />}</div>
      ) : view === 'saved' ? (
        <SavedDeals onView={setView} />
      ) : (
        <RankedFeed
          key={view === 'search' ? `search:${submitted}` : view}
          view={view}
          query={submitted}
          events={events}
          onView={(next) => {
            setQuery('');
            setView(next);
          }}
        />
      )}
      <FeedSettings />
    </>
  );
}

function RankedFeed({
  view,
  query,
  events,
  onView,
}: {
  view: FeedSurface | 'search';
  query: string;
  events: ReturnType<typeof useDiscoveryEvents>;
  onView: (view: View) => void;
}) {
  const { t, locale } = useSession();
  const path = view === 'search' ? '/discovery/search' : '/discovery/feed';
  const params = view === 'search' ? { q: query } : { surface: view, platform: 'web' };
  const first = useApi<FeedPage>(path, params);
  const [more, setMore] = useState<FeedPage[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [filters, setFilters] = useState<DealFilters>(NO_DEAL_FILTERS);
  const [choosing, setChoosing] = useState(false);

  const pages = first.data ? [first.data, ...more] : [];
  const entries = pages.flatMap((page) => page.items.map((item) => ({ item, page })));
  const isDeal = (item: FeedEntry) => !item.item_kind || item.item_kind === 'listing' || item.item_kind === 'new_from_followed';
  const all = entries.filter(({ item }) => isDeal(item));
  // L10: niche, earning, discount and new-shop filters over the deals loaded so far.
  const kept = new Set<FeedEntry>(filterDeals(all.map(({ item }) => item as FeedEntry & { commission?: Terms }), filters));
  const active = [filters.niche !== '', filters.minEarnPaisa > 0, filters.discountOnly, filters.newShopsOnly].filter(Boolean).length;
  const filtering = active > 0;
  // M2: shop carousels and paid work keep their slots unless deals are being filtered.
  const items = entries.filter(({ item }) => (isDeal(item) ? kept.has(item) : !filtering));
  const niches = [...new Set(all.map(({ item }) => item.category))].sort();
  const next = pages.at(-1)?.next_cursor ?? null;

  /** Reads on until a page has a deal the filters keep, or the feed ends: a press always does something. */
  async function loadMore() {
    setError(null);
    const found: FeedPage[] = [];
    let cursor = next;
    try {
      while (cursor) {
        const page: FeedPage = await withLoader(api.get<FeedPage>(path, { ...params, cursor }));
        found.push(page);
        cursor = page.next_cursor;
        if (filterDeals(page.items.filter(isDeal) as (FeedEntry & { commission?: Terms })[], filters).length) break;
      }
    } catch (caught) {
      setError(caught);
    }
    if (found.length) setMore((current) => [...current, ...found]);
  }

  const fields = (
    <>
      <label>
        <span>{t('ld.filterNiche')}</span>
        <select className="select" value={filters.niche} onChange={(e) => setFilters({ ...filters, niche: e.target.value })}>
          <option value="">{t('ld.filterAll')}</option>
          {niches.map((niche) => (
            <option key={niche} value={niche}>
              {codeText(niche, locale)}
            </option>
          ))}
        </select>
      </label>
      <label>
        <span>{t('ld.filterEarn')}</span>
        <select className="select" value={filters.minEarnPaisa} onChange={(e) => setFilters({ ...filters, minEarnPaisa: Number(e.target.value) })}>
          {EARN_STEPS.map((step) => (
            <option key={step} value={step}>
              {step ? formatPaisa(step, { locale }) : t('ld.filterAll')}
            </option>
          ))}
        </select>
      </label>
      <label className="dealfilters__check">
        <input type="checkbox" checked={filters.discountOnly} onChange={(e) => setFilters({ ...filters, discountOnly: e.target.checked })} />
        <span>{t('ld.filterDiscount')}</span>
      </label>
      <label className="dealfilters__check">
        <input type="checkbox" checked={filters.newShopsOnly} onChange={(e) => setFilters({ ...filters, newShopsOnly: e.target.checked })} data-testid="filter-new-shops" />
        <span>{t('ld.filterNewShops')}</span>
      </label>
    </>
  );

  return (
    <div className="feedlayout">
      <div className="feedlayout__main stack">
      {first.error ? <ErrorState error={first.error} onRetry={first.reload} /> : null}
      {error ? <ErrorState error={error} /> : null}
      {all.length ? (
        <>
          <div className="dealfilters sf-wide" role="group" aria-label={t('ld.filterNiche')}>
            {fields}
          </div>
          {/* Creator Studio final (M7): on a phone the filters open from the bottom. */}
          <button type="button" className="sf-btn sf-narrow" onClick={() => setChoosing(true)} data-testid="filters-open">
            {t('wk.filter')}
            {active ? ` (${locale === 'bn' ? toBnDigits(String(active)) : active})` : ''}
          </button>
          {choosing ? (
            <Modal label={t('wk.filter')} className="sf-sheet" onClose={() => setChoosing(false)}>
              <h2 className="sf-title">{t('wk.filter')}</h2>
              <div className="dealfilters">{fields}</div>
              <button type="button" className="sf-btn sf-btn--main sf-btn--big" onClick={() => setChoosing(false)}>
                {t('wk.filterShow', { n: items.length })}
              </button>
            </Modal>
          ) : null}
        </>
      ) : null}
      {!first.data && !first.error ? (
        // S5/S3: the feed's own placeholder while it loads (the area was blank for seconds).
        <Card>
          <LoadingBlock rows={4} columns={2} />
        </Card>
      ) : null}
      {first.data && all.length === 0 ? (
        <FeedEmpty view={view} reason={first.data.empty_reason} onView={onView} />
      ) : null}
      {filtering && all.length > 0 && items.length === 0 ? (
        <Card>
          <EmptyState
            icon="search"
            title={t('ld.filterNone')}
            hint={next ? t('fe.filterMore') : undefined}
            action={
              <button type="button" className="btn btn--sm" onClick={() => setFilters(NO_DEAL_FILTERS)} data-testid="filters-clear">
                {t('fe.filterClear')}
              </button>
            }
          />
        </Card>
      ) : null}
      <div className="grid2">
        {items.map(({ item, page }) => {
          const where: FeedPosition = { surface: page.surface, request_id: page.request_id, position: item.position };
          if (item.item_kind === 'shop') {
            return <ShopCarousel key={`${page.request_id}:s${item.position}`} shops={item.shops ?? []} />;
          }
          if (item.item_kind === 'paid_work') {
            return (
              <PaidWorkCard
                key={`${page.request_id}:p${item.position}`}
                state={item.state ?? 'EARLY_ACCESS'}
                briefs={item.briefs ?? []}
                where={where}
              />
            );
          }
          return (
            <DealCard
              key={`${page.request_id}:${item.id}`}
              item={item}
              where={where}
              fromFollowed={item.item_kind === 'new_from_followed'}
              cardRef={events.watch(item.id, where)}
              onOpen={() => events.track({ type: 'open', listing_id: item.id, ...where })}
              hideable
            />
          );
        })}
      </div>
      {next && all.length ? (
        <button type="button" className="btn" onClick={() => void loadMore()} data-testid="feed-more">
          {t(filtering && !items.length ? 'fe.more' : 'deal.feed.more')}
        </button>
      ) : null}
      </div>
      <aside className="feedlayout__rail stack">
        {first.data?.followers ? (
          <Card>
            <p style={{ margin: 0 }}>{first.data.followers === 1 ? t('cf.followersOne') : t('cf.followers', { n: first.data.followers })}</p>
          </Card>
        ) : null}
        {first.data?.completeness ? <MatchCard meter={first.data.completeness} /> : null}
      </aside>
    </div>
  );
}

/** What the suggestions still need, each with its own link; not the percentage of the profile. */
function MatchCard({ meter }: { meter: Completeness }) {
  const { t } = useSession();
  if (meter.done >= meter.total) return null;
  const at = t('sd.match.at', { n: meter.done, of: meter.total });
  return (
    <Card title={t('sd.match')}>
      <p className="card__hint">{at}</p>
      <progress max={meter.total} value={meter.done} style={{ width: '100%' }} aria-label={at} />
      <ul style={{ margin: '8px 0', paddingLeft: 18 }} data-testid="match-missing">
        {meter.missing
          .filter((key): key is MatchKey => key in MATCH_HREF)
          .map((key) => (
            <li key={key}>
              <Link className="sf-link" href={MATCH_HREF[key]}>
                {t(`sd.match.${key}`)}
              </Link>
            </li>
          ))}
      </ul>
      <p className="card__hint">
        {t('sd.match.only')}{' '}
        <Link className="sf-link" href="/studio/profile">
          {t('nav.profile')}
        </Link>
      </p>
    </Card>
  );
}

/** Why there is no deal here, and what to do about it (`lib/feed-empty.ts`). */
function FeedEmpty({ view, reason, onView }: { view: FeedSurface | 'search'; reason: string | undefined; onView: (view: View) => void }) {
  const { t } = useSession();
  const words = emptyWords(view, reason);
  const go: EmptyGo = emptyAction(view, reason);
  return (
    <Card>
      <div data-testid="feed-empty" data-reason={reason}>
        <EmptyState
          icon="search"
          title={t(words.title as StringKey)}
          hint={words.hint ? t(words.hint as StringKey) : undefined}
          action={
            go.view ? (
              <button type="button" className="btn btn--sm" onClick={() => onView(go.view ?? 'for_you')}>
                {t(go.label as StringKey)}
              </button>
            ) : (
              <Link className="btn btn--sm" href={go.href ?? '/studio/brands'}>
                {t(go.label as StringKey)}
              </Link>
            )
          }
        />
      </div>
    </Card>
  );
}

/** M2: "Shops you may like": a row of shops, none the creator already follows. */
function ShopCarousel({ shops }: { shops: ShopCardView[] }) {
  const { t, locale } = useSession();
  if (!shops.length) return null;
  return (
    <section className="card card__body" style={{ gridColumn: '1 / -1' }} data-testid="shop-carousel">
      <h3 className="card__title">{t('cf.shops')}</h3>
      <div style={{ display: 'flex', gap: 10, overflowX: 'auto' }}>
        {shops.map((shop) => (
          <Link
            key={shop.seller_tenant_id}
            href="/studio/brands"
            className="matchcard"
            style={{ minWidth: 150 }}
          >
            {shop.logo_url ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={shop.logo_url} alt="" width={40} height={40} style={{ borderRadius: 8, objectFit: 'cover' }} />
            ) : null}
            <strong>{shop.name}</strong>
            <span className="table__sub">{codeText(shop.category, locale)}</span>
            <span className="table__sub">{t('cf.shopDeals', { n: shop.live_deals })}</span>
          </Link>
        ))}
      </div>
    </section>
  );
}

/** M2: paid work. While campaigns are not open it is "Early access" and its button only
 * records interest (never an error to the creator). */
export function PaidWorkCard({
  state,
  briefs,
  where,
}: {
  state: 'OPEN' | 'EARLY_ACCESS';
  briefs: { campaign_id: string; title: string }[];
  where: FeedPosition | null;
}) {
  const { t } = useSession();
  const [sent, setSent] = useState(false);
  if (state === 'OPEN') {
    return (
      <Card title={t('cf.paidOpen')}>
        <ul style={{ margin: 0, paddingLeft: 18 }}>
          {briefs.map((brief) => (
            <li key={brief.campaign_id}>
              <Link href={`/studio/opportunities/${brief.campaign_id}`}>{brief.title}</Link>
            </li>
          ))}
        </ul>
      </Card>
    );
  }
  return (
    <Card title={t('cf.paidTitle')} actions={<Chip label={t('cf.paidEarly')} />}>
      <p className="card__hint">{t('cf.paidEarlyBody')}</p>
      {sent ? (
        <p className="card__hint">{t('cf.paidThanks')}</p>
      ) : (
        <button
          type="button"
          className="btn btn--primary btn--sm"
          onClick={() => {
            // Records interest only; a failure is not shown (it never blocks the creator).
            void api.post('/market/paid-work/interest', { surface: where?.surface ?? 'paid_work' }).catch(() => undefined);
            setSent(true);
          }}
        >
          {t('cf.paidWant')}
        </button>
      )}
    </Card>
  );
}

export function DealCard({
  item,
  where,
  cardRef,
  onOpen,
  onHidden,
  hideable = false,
  fromFollowed = false,
}: {
  item: DiscoveryItem;
  where: FeedPosition | null;
  cardRef?: (element: Element | null) => (() => void) | undefined;
  onOpen?: () => void;
  onHidden?: () => void;
  /** M6: "Not for me" with a reason, then "Hidden for 90 days · Undo" in its place. */
  hideable?: boolean;
  fromFollowed?: boolean;
}) {
  const { t, locale } = useSession();
  const [saved, setSaved] = useState(item.saved);
  const [hiding, setHiding] = useState(false);
  const [hidden, setHidden] = useState(false);
  const [why, setWhy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function toggleSave() {
    setError(null);
    try {
      if (saved) {
        await api.delete(`/market/listings/${item.id}/save`);
      } else {
        await api.post(`/market/listings/${item.id}/save`, where ?? undefined);
      }
      setSaved(!saved);
    } catch (caught) {
      setError(caught);
    }
  }

  async function hide(reason: HideReason) {
    setError(null);
    try {
      await api.post(`/market/listings/${item.id}/hide`, { reason, ...(where ?? {}) });
      setHiding(false);
      if (hideable) setHidden(true);
      onHidden?.();
    } catch (caught) {
      setError(caught);
    }
  }

  async function undo() {
    setError(null);
    try {
      await api.delete(`/market/listings/${item.id}/hide`);
      setHidden(false);
    } catch (caught) {
      setError(caught);
    }
  }

  if (hidden) {
    return (
      <Card>
        {error ? <ErrorState error={error} /> : null}
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', justifyContent: 'space-between' }}>
          <span className="card__hint">{t('cf.hidden')}</span>
          <button type="button" className="btn btn--sm" onClick={() => void undo()}>
            {t('sf.undo')}
          </button>
        </div>
      </Card>
    );
  }

  const title = (locale === 'bn' ? item.title_bn : null) ?? item.title_en;
  const whyLines = [
    ...item.reason_chips.map((chip) => chipText(chip, locale)),
    ...(fromFollowed ? [t('cf.newFromFollowed')] : []),
    ...(item.explore ? [t('disc.explore')] : []),
  ];
  return (
    <div ref={cardRef}>
      <Card
        title={title}
        hint={`${formatPaisa(item.display_price_paisa, { locale })} · ${t('deal.by', { seller: item.seller_name })}`}
        actions={fromFollowed ? <Chip label={t('cf.newFromFollowed')} tone="good" /> : item.explore ? <Chip label={t('disc.explore')} /> : null}
      >
        {error ? <ErrorState error={error} /> : null}
        {item.image_urls[0] ? (
          // Presigned storage links; no image optimiser on this plan.
          // eslint-disable-next-line @next/next/no-img-element
          <span className={item.video_seconds ? 'playmark' : undefined}><img src={item.image_urls[0]} alt="" loading="lazy" style={{ width: '100%', maxHeight: 180, objectFit: 'cover', borderRadius: 8 }} /></span>
        ) : null}
        <p className="dealcard__earn">
          {/* L10: what the creator earns (an estimate, "~"), the buyer discount, shop trust and how many are on it. */}
          <strong>{t('ld.cardEarn', { amount: formatPaisa(cardEarnPaisa(item as DiscoveryItem & { commission?: Terms }), { locale }) })}</strong>{' '}
          <span className="card__hint">{t('ld.perDelivered')}</span>
        </p>
        <div className="dealcard__facts">
          {cardDiscountPct(item as DiscoveryItem & { commission?: Terms }) > 0 ? (
            <Chip label={t('ld.cardDiscount', { pct: cardDiscountPct(item as DiscoveryItem & { commission?: Terms }) })} tone="warn" />
          ) : null}
          <Chip label={t('ld.verifiedShop')} tone="good" />
          {item.badges.map((badge) => (
            <Chip key={badge} label={t(`trust.badge.${badge}` as StringKey)} tone="good" />
          ))}
          {(item as DiscoveryItem & { creators_earning_band?: string | null }).creators_earning_band ? (
            <Chip
              label={t('ld.cardCreators', {
                band: String((item as DiscoveryItem & { creators_earning_band?: string | null }).creators_earning_band),
              })}
            />
          ) : null}
        </div>
        {item.reason_chips.length ? (
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 8 }}>
            {item.reason_chips.map((chip) => (
              <Chip key={chip.code} label={chipText(chip, locale)} tone="good" />
            ))}
          </div>
        ) : null}
        {/* M4: "Why this?" lists the card's reasons in plain words, from the same real features as its chips. */}
        {whyLines.length ? (
          <>
            <button type="button" className="btn btn--ghost btn--sm" aria-expanded={why} onClick={() => setWhy(!why)}>
              {t('sf.whyThis')}
            </button>
            {why ? (
              <ul className="card__hint" style={{ margin: '6px 0', paddingLeft: 18 }} data-testid="why-this">
                {whyLines.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            ) : null}
          </>
        ) : null}
        {hiding ? (
          <div style={{ display: 'grid', gap: 6 }} role="group" aria-label={t('disc.hideTitle')}>
            <span className="card__hint">{t('disc.hideTitle')}</span>
            {HIDE_REASONS.map((reason) => (
              <button key={reason} type="button" className="btn btn--sm" onClick={() => void hide(reason)}>
                {t(`disc.hide.${reason}`)}
              </button>
            ))}
            <button type="button" className="btn btn--ghost btn--sm" onClick={() => setHiding(false)}>
              {t('deal.cancel')}
            </button>
          </div>
        ) : (
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <Link className="btn btn--primary btn--sm" href={dealHref(item.slug, where)} onClick={onOpen}>
              {t('deal.open')}
            </Link>
            <button type="button" className="btn btn--sm" aria-pressed={saved} onClick={() => void toggleSave()}>
              {saved ? t('disc.saved') : t('disc.save')}
            </button>
            {onHidden || hideable ? (
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => setHiding(true)}>
                {t('disc.hide')}
              </button>
            ) : null}
          </div>
        )}
      </Card>
    </div>
  );
}

function SavedDeals({ onView }: { onView: (view: View) => void }) {
  const { t } = useSession();
  const saved = useApi<{ items: DiscoveryItem[] }>('/market/saved');
  return (
    <>
      {saved.error ? <ErrorState error={saved.error} onRetry={saved.reload} /> : null}
      {saved.data && saved.data.items.length === 0 ? (
        <Card>
          <EmptyState
            title={t('fe.saved')}
            hint={t('fe.savedHint')}
            action={
              <button type="button" className="btn btn--sm" onClick={() => onView('for_you')}>
                {t('fe.go.forYou')}
              </button>
            }
          />
        </Card>
      ) : null}
      <div className="grid2">
        {(saved.data?.items ?? []).map((item) => (
          <DealCard key={item.id} item={{ ...item, reason_chips: item.reason_chips ?? [], saved: true }} where={null} />
        ))}
      </div>
    </>
  );
}

/** Muted categories, the morning digest and the sellers this creator follows. */
export function FeedSettings({ open = false }: { open?: boolean } = {}) {
  const { t, locale } = useSession();
  const prefs = useApi<Preferences>('/discovery/preferences');
  const categories = useApi<{ items: { slug: string; name_en: string; name_bn: string }[] }>('/market/categories');
  const follows = useApi<{ items: FollowView[] }>('/market/follows');
  const [draft, setDraft] = useState<Preferences | null>(null);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const current = draft ?? prefs.data;

  async function save() {
    if (!current) return;
    setError(null);
    try {
      await api.patch('/discovery/preferences', current);
      setDraft(null);
      setSaved(true);
      prefs.reload();
    } catch (caught) {
      setError(caught);
    }
  }

  async function unfollow(id: string) {
    setError(null);
    try {
      await api.delete(`/market/follows/${id}`);
      follows.reload();
    } catch (caught) {
      setError(caught);
    }
  }

  return (
    <details className="card" open={open}>
      <summary className="card__body" style={{ cursor: 'pointer' }}>
        <strong>{t('disc.prefs')}</strong>
      </summary>
      <div className="card__body" style={{ display: 'grid', gap: 12 }}>
        {error ? <ErrorState error={error} /> : null}
        {current ? (
          <>
            <fieldset style={{ display: 'flex', gap: 12, flexWrap: 'wrap', border: 0, padding: 0 }}>
              <legend className="card__hint">{t('disc.prefsMuted')}</legend>
              {(categories.data?.items ?? []).map((category) => (
                <label key={category.slug} style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                  <input
                    type="checkbox"
                    checked={current.muted_categories.includes(category.slug)}
                    onChange={(event) => {
                      setSaved(false);
                      setDraft({
                        ...current,
                        muted_categories: event.target.checked
                          ? [...current.muted_categories, category.slug]
                          : current.muted_categories.filter((slug) => slug !== category.slug),
                      });
                    }}
                  />
                  {locale === 'bn' ? category.name_bn : category.name_en}
                </label>
              ))}
            </fieldset>
            <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
              <input
                type="checkbox"
                checked={!current.digest_off}
                onChange={(event) => {
                  setSaved(false);
                  setDraft({ ...current, digest_off: !event.target.checked });
                }}
              />
              {t('disc.prefsDigest')}
            </label>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <button type="button" className="btn btn--primary btn--sm" disabled={!draft} onClick={() => void save()}>
                {t('disc.prefsSave')}
              </button>
              {saved ? <span className="card__hint">{t('disc.prefsSaved')}</span> : null}
            </div>
          </>
        ) : null}
        {(follows.data?.items ?? []).length ? (
          <div style={{ display: 'grid', gap: 6 }}>
            <strong>{t('disc.followsTitle')}</strong>
            {(follows.data?.items ?? []).map((follow) => (
              <div key={follow.id} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                <span>{follow.seller_name}</span>
                <button type="button" className="btn btn--ghost btn--sm" onClick={() => void unfollow(follow.id)}>
                  {t('disc.unfollow')}
                </button>
              </div>
            ))}
          </div>
        ) : null}
      </div>
    </details>
  );
}
