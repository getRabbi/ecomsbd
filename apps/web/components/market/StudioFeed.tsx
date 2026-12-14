'use client';

import Link from 'next/link';
import { useState, type FormEvent } from 'react';

import { Card, Chip, EmptyState, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import {
  chipText,
  dealHref,
  FEED_SURFACES,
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
import type { StringKey } from '@/lib/i18n';
import { EARN_STEPS, NO_DEAL_FILTERS, cardDiscountPct, cardEarnPaisa, filterDeals, toBnDigits, type DealFilters, type ShopRating } from '@/lib/listings';
import type { Terms } from '@/lib/market';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

import { useDiscoveryEvents } from './useDiscoveryEvents';

type View = FeedSurface | 'search' | 'saved';

/**
 * The Studio feed (V5 §4.9, WP-M5.8): For you, Trending, New and Following,
 * ranked by the discovery engine, plus search (English, Bangla, Banglish) and
 * saved deals. Every card says why it is there (reason chips), can be saved
 * or hidden with a reason, and counts an impression once it has been at least
 * half visible for a second.
 */
export function StudioFeed() {
  const { t } = useSession();
  const [view, setView] = useState<View>('for_you');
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
      <form onSubmit={search} role="search" style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <input
          className="input"
          type="search"
          value={query}
          maxLength={120}
          placeholder={t('disc.searchHint')}
          aria-label={t('disc.search')}
          onChange={(event) => setQuery(event.target.value)}
          style={{ flex: '1 1 260px' }}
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
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }} role="tablist" aria-label={t('deal.feed.title')}>
        {FEED_SURFACES.map((surface) => (
          <button
            key={surface}
            type="button"
            role="tab"
            aria-selected={view === surface}
            className={`btn btn--sm${view === surface ? ' btn--primary' : ''}`}
            onClick={() => setView(surface)}
          >
            {t(`disc.tab.${surface}`)}
          </button>
        ))}
        <button
          type="button"
          role="tab"
          aria-selected={view === 'saved'}
          className={`btn btn--sm${view === 'saved' ? ' btn--primary' : ''}`}
          onClick={() => setView('saved')}
        >
          {t('disc.savedTitle')}
        </button>
      </div>
      {view === 'saved' ? (
        <SavedDeals />
      ) : (
        <RankedFeed
          key={view === 'search' ? `search:${submitted}` : view}
          view={view}
          query={submitted}
          events={events}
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
}: {
  view: FeedSurface | 'search';
  query: string;
  events: ReturnType<typeof useDiscoveryEvents>;
}) {
  const { t } = useSession();
  const path = view === 'search' ? '/discovery/search' : '/discovery/feed';
  const params = view === 'search' ? { q: query } : { surface: view, platform: 'web' };
  const first = useApi<DiscoveryPage>(path, params);
  const [more, setMore] = useState<DiscoveryPage[]>([]);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [error, setError] = useState<unknown>(null);
  const [filters, setFilters] = useState<DealFilters>(NO_DEAL_FILTERS);
  const { locale } = useSession();

  const pages = first.data ? [first.data, ...more] : [];
  const all = pages.flatMap((page) => page.items.map((item) => ({ item, page }))).filter(({ item }) => !hidden.has(item.id));
  // L10: niche, earning, discount and new-shop filters over the deals loaded so far.
  const kept = new Set(filterDeals(all.map(({ item }) => item as DiscoveryItem & { commission?: Terms }), filters));
  const items = all.filter(({ item }) => kept.has(item));
  const niches = [...new Set(all.map(({ item }) => item.category))].sort();
  const filtering = filters.niche !== '' || filters.minEarnPaisa > 0 || filters.discountOnly || filters.newShopsOnly;
  const next = pages.at(-1)?.next_cursor ?? null;

  async function loadMore() {
    if (!next) return;
    setError(null);
    try {
      const page = await api.get<DiscoveryPage>(path, { ...params, cursor: next });
      setMore((current) => [...current, page]);
    } catch (caught) {
      setError(caught);
    }
  }

  return (
    <>
      {first.error ? <ErrorState error={first.error} onRetry={first.reload} /> : null}
      {error ? <ErrorState error={error} /> : null}
      {all.length ? (
        <div className="dealfilters" role="group" aria-label={t('ld.filterNiche')}>
          <label>
            <span>{t('ld.filterNiche')}</span>
            <select className="select" value={filters.niche} onChange={(e) => setFilters({ ...filters, niche: e.target.value })}>
              <option value="">{t('ld.filterAll')}</option>
              {niches.map((niche) => (
                <option key={niche} value={niche}>
                  {niche.replace(/-/g, ' ')}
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
            <input type="checkbox" checked={filters.newShopsOnly} onChange={(e) => setFilters({ ...filters, newShopsOnly: e.target.checked })} />
            <span>{t('ld.filterNewShops')}</span>
          </label>
        </div>
      ) : null}
      {first.data && all.length === 0 ? (
        <Card>
          <EmptyState title={t(`disc.empty.${view}`)} />
        </Card>
      ) : null}
      {filtering && all.length > 0 && items.length === 0 ? <p className="card__hint">{t('ld.filterNone')}</p> : null}
      <div className="grid2">
        {items.map(({ item, page }) => {
          const where: FeedPosition = { surface: page.surface, request_id: page.request_id, position: item.position };
          return (
            <DealCard
              key={`${page.request_id}:${item.id}`}
              item={item}
              where={where}
              cardRef={events.watch(item.id, where)}
              onOpen={() => events.track({ type: 'open', listing_id: item.id, ...where })}
              onHidden={() => setHidden((current) => new Set(current).add(item.id))}
            />
          );
        })}
      </div>
      {next ? (
        <button type="button" className="btn" onClick={() => void loadMore()}>
          {t('deal.feed.more')}
        </button>
      ) : null}
    </>
  );
}

const bnIf = (locale: string, text: string) => (locale === 'bn' ? toBnDigits(text) : text);

export function DealCard({
  item,
  where,
  cardRef,
  onOpen,
  onHidden,
}: {
  item: DiscoveryItem;
  where: FeedPosition | null;
  cardRef?: (element: Element | null) => (() => void) | undefined;
  onOpen?: () => void;
  onHidden?: () => void;
}) {
  const { t, locale } = useSession();
  const [saved, setSaved] = useState(item.saved);
  const [hiding, setHiding] = useState(false);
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
      onHidden?.();
    } catch (caught) {
      setError(caught);
    }
  }

  const title = (locale === 'bn' ? item.title_bn : null) ?? item.title_en;
  return (
    <div ref={cardRef}>
      <Card
        title={title}
        hint={`${formatPaisa(item.display_price_paisa, { locale })} · ${t('deal.by', { seller: item.seller_name })}`}
        actions={item.explore ? <Chip label={t('disc.explore')} /> : null}
      >
        {error ? <ErrorState error={error} /> : null}
        {item.image_urls[0] ? (
          // Presigned storage links; no image optimiser on this plan.
          // eslint-disable-next-line @next/next/no-img-element
          <img src={item.image_urls[0]} alt="" loading="lazy" style={{ width: '100%', maxHeight: 180, objectFit: 'cover', borderRadius: 8 }} />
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
          {(item as DiscoveryItem & { shop_rating?: ShopRating | null }).shop_rating ? (
            <Chip
              label={t('ld.shopRating', {
                rating: bnIf(locale, (item as DiscoveryItem & { shop_rating: ShopRating }).shop_rating.rating),
                count: bnIf(locale, String((item as DiscoveryItem & { shop_rating: ShopRating }).shop_rating.reviews)),
              })}
              tone="good"
            />
          ) : null}
          {(item as DiscoveryItem & { shop_new?: boolean }).shop_new ? <Chip label={t('ld.newShop')} /> : null}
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
            {onHidden ? (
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

function SavedDeals() {
  const { t } = useSession();
  const saved = useApi<{ items: DiscoveryItem[] }>('/market/saved');
  return (
    <>
      {saved.error ? <ErrorState error={saved.error} onRetry={saved.reload} /> : null}
      {saved.data && saved.data.items.length === 0 ? (
        <Card>
          <EmptyState title={t('disc.savedTitle')} />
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
