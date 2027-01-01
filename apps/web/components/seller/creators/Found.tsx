'use client';

import '@/lib/network-screen-register';
import { useState } from 'react';

import { useDiscoveryEvents } from '@/components/market/useDiscoveryEvents';
import type { CreatorActions } from '@/components/market-v2/actions';
import { InvitePanel } from '@/components/network/CreatorCards';
import { Nothing, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { NO_FILTERS, type ExploreCard, type ExplorePage } from '@/lib/hire-explore';
import { CREATOR_EVENTS, type Served } from '@/lib/hire-signals';
import { fromExplore } from '@/lib/market-v2';
import { filtersOn, findPath, SELL, type Find } from '@/lib/seller-find';
import { useApi, type AsyncState } from '@/lib/useApi';

import { CardsOnTheWay, FindCard, useTotals, useWords, type View } from './FindCard';

type Page = Served & ExplorePage;

/** Cards of the search, each seen and opened one counted. */
export function Cards({
  page,
  items,
  offset = 0,
  surface = 'explore',
  view,
  actions,
}: {
  page: Served;
  items: ExploreCard[];
  offset?: number;
  /** `null`: a list nobody counts. */
  surface?: 'explore' | 'spotlight' | null;
  view: View;
  actions: CreatorActions;
}) {
  const words = useWords();
  const events = useDiscoveryEvents(CREATOR_EVENTS);
  const creators = items.map(fromExplore);
  const totals = useTotals(creators.map((creator) => creator.prices), view.goal);
  return (
    <div className="sl-cards">
      {items.map((card, i) => {
        const creator = creators[i]!;
        return (
          <FindCard
            key={card.handle}
            cardRef={surface ? events.watch(card.handle, { surface, request_id: page.request_id ?? '', position: offset + i + 1 }) : undefined}
            onOpen={() => surface && events.track({ type: 'open', creator_handle: card.handle, surface })}
            subject={{ creator }}
            actions={actions}
            view={view}
            totals={totals}
            {...words(card)}
          />
        );
      })}
    </div>
  );
}

/** What the search found: 24 at a time, the next ones under the last. */
export function Found({
  first,
  find,
  skip = [],
  onClear,
  view,
  actions,
}: {
  first: AsyncState<Page>;
  find: Find;
  /** Creators who are on the page already. */
  skip?: string[];
  onClear: () => void;
  view: View;
  actions: CreatorActions;
}) {
  const { t, count } = useSums();
  const path = findPath(find);
  const [later, setLater] = useState<{ path: string; pages: Page[] }>({ path, pages: [] });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  if (first.error && !first.data) return <ErrorState error={first.error} onRetry={first.reload} />;
  if (!first.data) return <CardsOnTheWay n={6} />;
  const pages = [first.data, ...(later.path === path ? later.pages : [])];
  const next = pages.at(-1)!.next_offset;

  async function more() {
    if (next === null) return;
    setBusy(true);
    setError(null);
    try {
      const page = await api.get<Page>(findPath(find, next));
      setLater({ path, pages: [...pages.slice(1), page] });
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  if (!first.data.items.length) return <Nobody find={find} onClear={onClear} />;
  let offset = 0;
  return (
    <section className="sf-block" aria-busy={first.refreshing} data-testid="explore-found">
      {skip.length ? null : (
        <p className="sf-soft" role="status">
          {t('s.find.n', { n: first.data.total, count: count(first.data.total) })}
        </p>
      )}
      {pages.map((page, i) => {
        const at = offset;
        offset += page.items.length;
        return <Cards key={i} page={page} items={page.items.filter((card) => !skip.includes(card.handle))} offset={at} view={view} actions={actions} />;
      })}
      {error ? <ErrorState error={error} /> : null}
      {next !== null ? (
        <button type="button" className="sf-btn sl-further" disabled={busy} onClick={() => void more()} data-testid="find-more">
          {t('s.find.more')}
        </button>
      ) : null}
    </section>
  );
}

function Nobody({ find, onClear }: { find: Find; onClear: () => void }) {
  const { t } = useSums();
  if (filtersOn(find) || find.filters.niche) {
    return (
      <Nothing title={t('empty.noMatch')}>
        <button type="button" className="sf-btn" data-testid="explore-clear" onClick={onClear}>
          {t('empty.clear')}
        </button>
      </Nothing>
    );
  }
  if (find.tab === 'working') return <Nothing title={t('s.find.none.working')} hint={t('s.find.none.workingHint')} />;
  if (find.tab === 'new') return <Nothing title={t('s.find.none.new')} hint={t('s.find.none.newHint')} />;
  if (find.goal !== SELL) return <Nothing title={t('s.find.none.goal')} hint={t('s.find.none.goalHint')} />;
  return (
    // Nobody at all is real on a first day: a shop never sees test creators.
    <div className="sf-block" data-testid="explore-joining">
      <Nothing title={t('empty.joining')} hint={t('empty.joiningBody')} />
      <InvitePanel />
    </div>
  );
}

const EVERYONE: Find = { goal: SELL, tab: 'you', following: false, list: '', compare: [], filters: NO_FILTERS };

/** After the last match: everybody else, so the list does not end at the matching's edge. */
export function Everyone({ skip, view, actions }: { skip: string[]; view: View; actions: CreatorActions }) {
  const { t } = useSums();
  const first = useApi<Page>(findPath(EVERYONE));
  if (first.data && first.data.next_offset === null && first.data.items.every((card) => skip.includes(card.handle))) return null;
  return (
    <section className="sf-block" data-testid="find-everyone">
      {skip.length ? <h2 className="sl-h2">{t('s.find.everyone')}</h2> : null}
      <Found first={first} find={EVERYONE} skip={skip} onClear={() => undefined} view={view} actions={actions} />
    </section>
  );
}
