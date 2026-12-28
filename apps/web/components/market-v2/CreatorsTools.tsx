'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import dynamic from 'next/dynamic';
import Link from 'next/link';
import { useState, type FormEvent } from 'react';

import { LoadingBlock } from '@/components/ui';
import { FORMAT_CODES, formatName, platformName } from '@/lib/channel';
import { EXPLORE_SORTS, hasFilters, wrongNumbers, type ExploreFilters } from '@/lib/hire-explore';
import type { StringKey } from '@/lib/i18n';
import { COMMISSION_ONLY, TILE_FORMATS, type PriceRange } from '@/lib/market-v2';
import { formatPaisa } from '@/lib/money';
import { placementCopy } from '@/lib/placements';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';
import { categoryText } from '@/lib/words';

import { FormatIcon, Line, SLIDERS } from './icons';

// Fees P1: the guide and its drawings load when a seller opens it.
const AdPlacementGuide = dynamic(
  () => import('@/components/hire/AdPlacementGuide').then((m) => m.AdPlacementGuide),
  { ssr: false, loading: () => <LoadingBlock rows={3} columns={2} /> },
);

/**
 * "What do you want made?": the tile chooses which price the cards show and what the price
 * hint and "Lowest price" are about; it hides nobody. A commission starts from a listing.
 */
export function FormatTiles({
  prices,
  shown,
  onPick,
  niche,
}: {
  /** The lowest price of each format, over all creators. */
  prices: Record<string, number> | undefined;
  shown: string;
  onPick: (format: string) => void;
  niche: string;
}) {
  const { t, locale } = useSession();
  const [guide, setGuide] = useState(false);
  const range = useApi<PriceRange>('/creators/price-range', { format: shown, niche: niche || undefined });
  const { status, low_paisa: low, high_paisa: high } = range.data ?? {};
  const money = (paisa: number) => formatPaisa(paisa, { locale });
  const ads = placementCopy[locale];
  return (
    <section className="mv-block" data-testid="format-tiles">
      <div className="mv-head">
        <h2>{t('mv.x.make')}</h2>
        {/* Fees P1: "Where your ad appears", closed until asked for. */}
        <button type="button" className="mv-link" aria-expanded={guide} onClick={() => setGuide(!guide)} data-testid="where-ads-appear">
          {ads.title}
        </button>
      </div>
      <div className="mv-formats">
        {TILE_FORMATS.map((format) => {
          const from = prices?.[format];
          return (
            <button key={format} type="button" className="mv-format" aria-pressed={shown === format} onClick={() => onPick(format)}>
              <span className="mv-format__icon">
                <FormatIcon format={format} />
              </span>
              <span>
                <b>{t(`mv.fmt.${format}`)}</b>
                {prices ? <span>{from === undefined ? t('mv.x.noOne') : t('mv.x.from', { price: money(from) })}</span> : null}
              </span>
            </button>
          );
        })}
        <Link href="/creators/deals/new" className="mv-format">
          <span className="mv-format__icon">
            <FormatIcon format={COMMISSION_ONLY} />
          </span>
          <span>
            <b>{t('mv.fmt.COMMISSION_ONLY')}</b>
            <span>{t('mv.x.commission')}</span>
          </span>
        </Link>
      </div>
      <p className="mv-hint" data-testid="price-hint">
        {status === 'OK' && low != null && high != null && range.data
          ? t('mv.x.range', { format: t(`mv.fmt.${shown}` as StringKey), low: money(low), high: money(high) })
          : t('mv.x.fee')}
      </p>
      {guide ? (
        <div className="mv-panel">
          <p className="mv-soft">{ads.lead}</p>
          <AdPlacementGuide />
        </div>
      ) : null}
    </section>
  );
}

/** The design's four orders first; the other three keep their place after them. */
const SORTS: Partial<Record<string, StringKey>> = {
  recommended: 'mv.x.sort.match',
  lowest_price: 'mv.x.sort.price',
  most_delivered: 'mv.x.sort.sold',
  top_rated: 'mv.x.sort.rating',
};
const ORDER = [...Object.keys(SORTS), ...EXPLORE_SORTS.filter((sort) => !SORTS[sort])];

/** Niche chips, the "Filters" button and the order of the cards. */
export function ChipsAndSort({
  niches,
  filters,
  filtersOpen,
  onFilters,
  onChange,
}: {
  niches: string[];
  filters: ExploreFilters;
  filtersOpen: boolean;
  onFilters: () => void;
  onChange: (changes: Partial<ExploreFilters>) => void;
}) {
  const { t, locale } = useSession();
  // A niche picked in the filters has its chip too, so it is seen and can be taken off.
  const all = filters.niche && !niches.includes(filters.niche) ? [filters.niche, ...niches] : niches;
  const narrowed = hasFilters({ ...filters, niche: '' });
  return (
    <div className="mv-bar-row">
      <div className="mv-chips mv-grow" role="group" aria-label={t('hire.ex.niche')}>
        <button type="button" className="mv-chip" aria-pressed={!filters.niche} onClick={() => onChange({ niche: '' })}>
          {t('mv.x.all')}
        </button>
        {all.map((niche) => (
          <button key={niche} type="button" className="mv-chip" aria-pressed={filters.niche === niche} onClick={() => onChange({ niche: filters.niche === niche ? '' : niche })}>
            {categoryText(niche, locale)}
          </button>
        ))}
      </div>
      <button type="button" className="mv-chip" aria-expanded={filtersOpen} data-on={narrowed || undefined} onClick={onFilters} data-testid="explore-filters">
        <Line d={SLIDERS} size={18} />
        {t('mv.x.filters')}
      </button>
      <label className="mv-sort">
        {t('mv.x.sort')}
        <select value={filters.sort} onChange={(event) => onChange({ sort: event.target.value })}>
          {ORDER.map((sort) => (
            <option key={sort} value={sort}>
              {t(SORTS[sort] ?? (`hire.ex.sort.${sort}` as StringKey))}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

const PLATFORMS = ['youtube', 'facebook_page', 'instagram', 'tiktok'];

/** Every filter of the search; they apply together with "Search". */
export function FilterPanel({ filters, advanced, onApply }: { filters: ExploreFilters; advanced: boolean; onApply: (filters: ExploreFilters) => void }) {
  const { t, locale } = useSession();
  const [draft, setDraft] = useState(filters);
  /** Said from the first Search on, then as the seller types. */
  const [checked, setChecked] = useState(false);
  const wrong = advanced && checked ? wrongNumbers(draft) : [];
  const categories = useApi<{ items: { slug: string; name_en: string; name_bn: string }[] }>('/market/categories');
  const set = (changes: Partial<ExploreFilters>) => setDraft((f) => ({ ...f, ...changes }));

  function search(event: FormEvent) {
    event.preventDefault();
    // QA-05: a number nobody can read is said, never dropped from the search.
    const unread = advanced ? wrongNumbers(draft) : [];
    setChecked(true);
    if (unread.length) {
      event.currentTarget.querySelector<HTMLInputElement>(`[name="${unread[0]}"]`)?.focus();
      return;
    }
    // The order may have changed beside the open form.
    onApply({ ...draft, sort: filters.sort });
  }

  return (
    <form onSubmit={search} className="mv-panel mv-filters" data-testid="explore-filter-form">
      <div className="mv-filters__grid">
        <label className="field">
          <span className="field__label">{t('hire.ex.search')}</span>
          <input value={draft.q} maxLength={80} onChange={(e) => set({ q: e.target.value })} />
        </label>
        <label className="field">
          <span className="field__label">{t('hire.rc.platform')}</span>
          <select value={draft.platform} onChange={(e) => set({ platform: e.target.value })}>
            <option value="">{t('hire.ex.any')}</option>
            {PLATFORMS.map((p) => (
              <option key={p} value={p}>
                {platformName(p)}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span className="field__label">{t('hire.ex.niche')}</span>
          <select value={draft.niche} onChange={(e) => set({ niche: e.target.value })}>
            <option value="">{t('hire.ex.any')}</option>
            {(categories.data?.items ?? []).map((c) => (
              <option key={c.slug} value={c.slug}>
                {locale === 'bn' ? c.name_bn : c.name_en}
              </option>
            ))}
          </select>
        </label>
        {advanced ? (
          <>
            {(
              [
                ['min_followers', 'hire.ex.minFollowers'],
                ['min_median_views', 'hire.ex.minViews'],
                ['max_price', 'hire.ex.maxPrice'],
              ] as const
            ).map(([key, label]) => (
              <label key={key} className="field">
                <span className="field__label">{t(label)}</span>
                <input
                  name={key}
                  inputMode="numeric"
                  value={draft[key]}
                  aria-invalid={wrong.includes(key) || undefined}
                  aria-describedby={`explore-${key}-help`}
                  onChange={(e) => set({ [key]: e.target.value })}
                />
                <span id={`explore-${key}-help`}>
                  {wrong.includes(key) ? (
                    <span className="field__hint field__hint--warn" role="alert">
                      {t('hire.ex.wrongNumber')}
                    </span>
                  ) : key === 'max_price' ? (
                    <span className="field__hint">{t('hire.ex.maxPriceHint')}</span>
                  ) : null}
                </span>
              </label>
            ))}
            <label className="field">
              <span className="field__label">{t('hire.rc.format')}</span>
              <select value={draft.format} onChange={(e) => set({ format: e.target.value })}>
                <option value="">{t('hire.ex.any')}</option>
                {FORMAT_CODES.map((f) => (
                  <option key={f} value={f}>
                    {formatName(f, locale)}
                  </option>
                ))}
              </select>
            </label>
          </>
        ) : null}
      </div>
      <div className="mv-bar-row">
        <label className="mv-check">
          <input type="checkbox" checked={draft.verified} onChange={(e) => set({ verified: e.target.checked })} />
          {t('hire.ex.verified')}
        </label>
        <label className="mv-check">
          <input type="checkbox" checked={draft.available} onChange={(e) => set({ available: e.target.checked })} />
          {t('hire.ex.available')}
        </label>
        <button className="mv-btn mv-btn--main" type="submit">
          {t('common.search')}
        </button>
      </div>
    </form>
  );
}
