'use client';

import '@/lib/network-screen-register';
import '@/lib/market-v2-register';
import '@/lib/seller-register';
import '@/components/market-v2/market-v2.css';
import '@/components/studio/studio.css';
import '../seller.css';
import { useState, type FormEvent } from 'react';

import { SellerFeed } from '@/components/market/SellerFeed';
import { useCreatorActions } from '@/components/market-v2/actions';
import { useInviteLink } from '@/components/market-v2/useInviteLink';
import { DealsNotOpen } from '@/components/network/Access';
import { PageHeader } from '@/components/shell';
import { useAddress, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { WhenNear } from '@/components/WhenNear';
import { featureOpen, featureState } from '@/lib/features';
import { hasFilters, MAX_COMPARE, NO_FILTERS, type ExplorePage } from '@/lib/hire-explore';
import type { Served } from '@/lib/hire-signals';
import { earnFromTerms } from '@/lib/listings';
import type { ListingView } from '@/lib/market';
import { addressOf, filtersOn, FIND_TABS, findPath, readFind, SELL, type FindTab } from '@/lib/seller-find';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';
import { categoryText } from '@/lib/words';

import { CompareBox } from './CompareBox';
import { Filters, SortBox } from './Filters';
import { CardsOnTheWay, type View } from './FindCard';
import { Everyone, Found } from './Found';
import { Goals } from './Goals';
import { MoreWays } from './MoreWays';
import { everySaved, Saved, type Lists } from './Saved';

const CHIPS = 6;
/** Prices, niches and the number beside a tab, when the list itself is not from the search. */
const FACTS = '/creators/explore?sort=recommended&limit=1';

/**
 * Find creators (seller app final, S4). The goal first, then who: matched to the shop,
 * working with it, saved, or new. Everything chosen is in the address. Without a filter the
 * matching decides the order of "For you"; with one it is the search over all creators.
 * Looking around needs no approval.
 */
export function FindCreators() {
  const { t, count, locale } = useSums();
  const { params, go, open, close } = useAddress();
  const { me, can, permissions } = useShop();
  const browse = can('market.view') || can('hire.manage') || featureOpen(me, 'explore');
  // The matched feed needs creator sales open and the role to see them; without it: the search.
  const feedOpen = featureState(me, 'deals') === 'OPEN' && can('market.view');
  const hiring = featureOpen(me, 'direct_hire');
  const find = readFind(params, hiring);
  const { goal, tab, filters } = find;
  const ready = permissions !== null && me !== null && browse;
  const matching = tab === 'you' && goal === SELL && feedOpen && !find.following && filters.sort === NO_FILTERS.sort && !hasFilters(filters);

  const first = useApi<Served & ExplorePage>(ready ? (matching || tab === 'saved' ? FACTS : findPath(find)) : null);
  const facts = first.data;
  const lists = useApi<Lists>(ready ? '/shortlists' : null);
  const products = useApi<{ items: ListingView[] }>(ready && feedOpen && goal === SELL ? '/market/listings' : null, { status: 'ACTIVE' });
  const actions = useCreatorActions({ lists: lists.data?.items, onListsChanged: lists.reload });
  const link = useInviteLink();
  const [typed, setTyped] = useState<string | null>(null);

  const view: View = {
    goal,
    mayHire: can('hire.manage'),
    pays: Object.fromEntries((products.data?.items ?? []).map((item) => [item.id, earnFromTerms(item.terms, item.display_price_paisa)])),
    compare: {
      has: (handle) => find.compare.includes(handle),
      full: find.compare.length >= MAX_COMPARE,
      toggle: (handle) => {
        const next = find.compare.includes(handle) ? find.compare.filter((one) => one !== handle) : [...find.compare, handle];
        go({ compare: next.join(',') || null }, 'replace');
      },
    },
  };
  const change = (changes: Record<string, string | null>) => go(changes, 'replace');
  const clear = () => {
    setTyped(null);
    // The order of the cards is not a filter: it stays as the seller chose it.
    change({ ...addressOf({ ...NO_FILTERS, sort: filters.sort }), following: null, ...(tab === 'you' ? { tab: null } : {}) });
  };
  const niches = (facts?.all_niches ?? []).slice(0, CHIPS);
  // A niche picked in the filters has its chip too, so it is seen and can be taken off.
  const chips = filters.niche && !niches.includes(filters.niche) ? [filters.niche, ...niches] : niches;
  const on = filtersOn(find);
  const numbers: Partial<Record<FindTab, number>> = { working: facts?.working, saved: lists.data ? everySaved(lists.data).length : undefined };

  function search(event: FormEvent) {
    event.preventDefault();
    if (typed !== null) change({ q: typed.trim() || null });
  }

  return (
    <>
      <PageHeader
        title={t('s.find.title')}
        subtitle={t(hiring ? 's.find.sub' : 's.find.subSell')}
        actions={
          browse ? (
            <button type="button" className="btn" disabled={link.busy} onClick={() => void link.copy()} data-testid="invite-by-link">
              {t(link.copied ? 'mv.h.copied' : 's.find.invite')}
            </button>
          ) : undefined
        }
      />
      <div className="content">
        <div className="sf-page sl-find">
          {link.problem ? <ErrorState error={link.problem} /> : null}
          {link.url && !link.copied ? <input className="sf-input" readOnly value={link.url} aria-label={t('s.find.invite')} onFocus={(event) => event.currentTarget.select()} /> : null}
          {permissions !== null && !browse ? <DealsNotOpen /> : null}
          {permissions === null ? <CardsOnTheWay /> : null}
          {ready ? (
            <>
              <Goals goal={goal} hiring={hiring} prices={facts?.all_prices} onPick={(next) => change({ goal: next === SELL ? null : next, format: null })} />
              <nav className="sf-tabs sl-tabs" aria-label={t('s.find.tabs')} data-testid="find-tabs">
                {FIND_TABS.map((one) => (
                  <button key={one} type="button" aria-current={one === tab ? 'page' : undefined} onClick={() => go({ tab: one === 'you' ? null : one, list: null }, 'push')}>
                    {t(`s.find.tab.${one}`)}
                    {numbers[one] ? ` (${count(numbers[one])})` : ''}
                  </button>
                ))}
              </nav>
              {tab === 'saved' ? null : (
                <>
                  <form className="sl-search sf-narrow" role="search" onSubmit={search}>
                    <input
                      className="sf-input"
                      type="search"
                      enterKeyHint="search"
                      maxLength={80}
                      aria-label={t('hire.ex.search')}
                      placeholder={t('s.find.search')}
                      value={typed ?? filters.q}
                      onChange={(event) => setTyped(event.target.value)}
                    />
                    <button type="button" className="sf-btn" onClick={() => open('filters')}>
                      {t('s.find.filter')}
                      {on ? ` (${count(on)})` : ''}
                    </button>
                  </form>
                  <div className="sl-bar sf-wide">
                    <div className="sl-chips" role="group" aria-label={t('hire.ex.niche')}>
                      <button type="button" aria-pressed={!filters.niche} onClick={() => change({ niche: null })}>
                        {t('mv.x.all')}
                      </button>
                      {chips.map((niche) => (
                        <button key={niche} type="button" aria-pressed={filters.niche === niche} onClick={() => change({ niche: filters.niche === niche ? null : niche })}>
                          {categoryText(niche, locale)}
                        </button>
                      ))}
                      {filters.q ? (
                        <button type="button" aria-pressed onClick={() => change({ q: null })} aria-label={t('s.find.unsearch', { q: filters.q })}>
                          “{filters.q}” ×
                        </button>
                      ) : null}
                    </div>
                    <button type="button" className="sf-btn" onClick={() => open('filters')} data-testid="explore-filters">
                      {t('mv.x.filters')}
                      {on ? ` (${count(on)})` : ''}
                    </button>
                    <SortBox goal={goal} value={filters.sort} onChange={(sort) => change(addressOf({ sort }))} />
                  </div>
                </>
              )}
              <CompareBox handles={find.compare} goal={goal} onClear={() => change({ compare: null })} />
              {tab === 'saved' ? (
                <Saved lists={lists} listId={find.list} onList={(id) => change({ list: id || null })} view={view} actions={actions} />
              ) : matching ? (
                <SellerFeed surface="for_you" actions={actions} view={view} then={(shown) => <Everyone skip={shown} view={view} actions={actions} />} />
              ) : (
                <Found first={first} find={find} onClear={clear} view={view} actions={actions} />
              )}
              <WhenNear>
                <MoreWays deals={feedOpen} view={view} actions={actions} />
              </WhenNear>
            </>
          ) : null}
        </div>
        {params.get('filters') === '1' && ready ? (
          <Filters
            find={find}
            onClose={() => close('filters')}
            onApply={(next) => {
              setTyped(null);
              // One step for the browser: the sheet goes and the list changes with it.
              change({ ...addressOf(next.filters), following: next.following ? '1' : null, goal: next.goal === SELL ? null : next.goal, filters: null, ...(params.get('tab') === 'following' ? { tab: null } : {}) });
            }}
          />
        ) : null}
        {actions.dialog}
      </div>
    </>
  );
}
