'use client';

import '@/lib/network-screen-register';
import { useState, type FormEvent } from 'react';

import { SidePanel } from '@/components/studio/SidePanel';
import { useSums } from '@/components/studio/parts';
import { FORMAT_CODES, formatName, platformName } from '@/lib/channel';
import { NO_FILTERS, wrongNumbers, type ExploreFilters, type ExplorePage } from '@/lib/hire-explore';
import type { StringKey } from '@/lib/i18n';
import type { NetLocale } from '@/lib/network';
import { COMMISSION_ONLY } from '@/lib/market-v2';
import { findPath, SELL, sortsFor, type Find } from '@/lib/seller-find';
import { useApi, useDebounced } from '@/lib/useApi';

const PLATFORMS = ['youtube', 'facebook_page', 'instagram', 'tiktok'];
const NUMBERS = [
  ['min_followers', 'hire.ex.minFollowers'],
  ['min_median_views', 'hire.ex.minViews'],
  ['max_price', 'hire.ex.maxPrice'],
] as const;

/** The orders of the design first, the other ones after them. */
const SORTS: Partial<Record<string, StringKey>> = {
  recommended: 'mv.x.sort.match',
  lowest_price: 'mv.x.sort.price',
  most_views: 's.find.sort.views',
  most_delivered: 'mv.x.sort.sold',
  top_rated: 'mv.x.sort.rating',
};

export function SortBox({ goal, value, onChange }: { goal: string; value: string; onChange: (sort: string) => void }) {
  const { t } = useSums();
  const all = sortsFor(goal);
  const order = [...Object.keys(SORTS).filter((sort) => all.includes(sort)), ...all.filter((sort) => !SORTS[sort])];
  return (
    <label className="sl-sort">
      <span>{t('mv.x.sort')}</span>
      <select className="sf-input" value={value} onChange={(event) => onChange(event.target.value)}>
        {order.map((sort) => (
          <option key={sort} value={sort}>
            {t(SORTS[sort] ?? (`hire.ex.sort.${sort}` as StringKey))}
          </option>
        ))}
      </select>
    </label>
  );
}

/**
 * Every filter of the search; a sheet on a phone. The button says how many creators there
 * are for what is set now, so nobody goes to an empty list.
 */
export function Filters({ find, onApply, onClose }: { find: Find; onApply: (find: Pick<Find, 'filters' | 'following' | 'goal'>) => void; onClose: () => void }) {
  const { t, locale, count } = useSums();
  const [draft, setDraft] = useState(find.filters);
  const [following, setFollowing] = useState(find.following);
  const [goal, setGoal] = useState(find.goal);
  const paid = find.goal !== SELL;
  /** QA-05: a number nobody can read is said, never dropped from the search. */
  const wrong = wrongNumbers(draft);
  const categories = useApi<{ items: { slug: string; name_en: string; name_bn: string }[] }>('/market/categories');
  const wanted: Find = { ...find, goal, following, filters: { ...draft, format: paid ? goal : '' }, tab: find.tab === 'saved' ? 'you' : find.tab };
  const asked = useDebounced(wrong.length ? null : `${findPath(wanted)}&limit=1`, 350);
  const answer = useApi<ExplorePage>(asked);
  const total = answer.data && !answer.refreshing ? answer.data.total : null;
  const set = (changes: Partial<ExploreFilters>) => setDraft((all) => ({ ...all, ...changes }));

  function show(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (wrong.length) event.currentTarget.querySelector<HTMLInputElement>(`[name="${wrong[0]}"]`)?.focus();
    else onApply(wanted);
  }

  const select = (label: string, value: string, options: { value: string; label: string }[], onChange: (value: string) => void, any = true) => (
    <label className="sf-field">
      <span>{label}</span>
      <select className="sf-input" value={value} onChange={(event) => onChange(event.target.value)}>
        {any ? <option value="">{t('hire.ex.any')}</option> : null}
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
  const check = (label: string, on: boolean, onChange: (on: boolean) => void) => (
    <label className="sl-check">
      <input type="checkbox" checked={on} onChange={(event) => onChange(event.target.checked)} />
      {label}
    </label>
  );
  return (
    <SidePanel
      title={t('mv.x.filters')}
      back={t('mv.close')}
      onClose={onClose}
      foot={
        <div className="sl-acts">
          <button
            type="button"
            className="sf-btn"
            onClick={() => {
              setDraft({ ...NO_FILTERS, sort: draft.sort });
              setFollowing(false);
            }}
          >
            {t('empty.clear')}
          </button>
          <button type="submit" form="find-filters" className="sf-btn sf-btn--main sl-grow" data-testid="filters-show">
            {total === null ? t('s.find.show') : t('s.find.showN', { n: total, count: count(total) })}
          </button>
        </div>
      }
    >
      <form id="find-filters" className="sl-form" onSubmit={show} data-testid="explore-filter-form">
        <label className="sf-field">
          <span>{t('hire.ex.search')}</span>
          <input className="sf-input" type="search" enterKeyHint="search" value={draft.q} maxLength={80} onChange={(event) => set({ q: event.target.value })} />
        </label>
        {select(
          t('hire.ex.niche'),
          draft.niche,
          (categories.data?.items ?? []).map((one) => ({ value: one.slug, label: locale === 'bn' ? one.name_bn : one.name_en })),
          (niche) => set({ niche }),
        )}
        {select(t('hire.rc.platform'), draft.platform, PLATFORMS.map((one) => ({ value: one, label: platformName(one) })), (platform) => set({ platform }))}
        {paid
          ? select(t('hire.rc.format'), goal, FORMAT_CODES.filter((code) => code !== COMMISSION_ONLY).map((code) => ({ value: code, label: formatName(code, locale as NetLocale) })), setGoal, false)
          : null}
        {NUMBERS.filter(([key]) => paid || key !== 'max_price').map(([key, label]) => (
          <label key={key} className="sf-field">
            <span>{t(label)}</span>
            <input
              className="sf-input"
              name={key}
              inputMode="numeric"
              value={draft[key]}
              aria-invalid={wrong.includes(key) || undefined}
              aria-describedby={`find-${key}`}
              onChange={(event) => set({ [key]: event.target.value })}
            />
            <small id={`find-${key}`} role={wrong.includes(key) ? 'alert' : undefined}>
              {wrong.includes(key) ? t('hire.ex.wrongNumber') : key === 'max_price' ? t('hire.ex.maxPriceHint') : null}
            </small>
          </label>
        ))}
        <SortBox goal={goal} value={draft.sort} onChange={(sort) => set({ sort })} />
        {check(t('hire.ex.verified'), draft.verified, (verified) => set({ verified }))}
        {check(t('hire.ex.available'), draft.available, (available) => set({ available }))}
        {check(t('s.find.followed'), following, setFollowing)}
      </form>
    </SidePanel>
  );
}
