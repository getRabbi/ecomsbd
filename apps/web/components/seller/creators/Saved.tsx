'use client';

import { useState, type FormEvent } from 'react';

import type { CreatorActions } from '@/components/market-v2/actions';
import { Modal } from '@/components/market-v2/Modal';
import { Nothing, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import type { ExploreCard, Shortlist, ShortlistItem } from '@/lib/hire-explore';
import { fromExplore } from '@/lib/market-v2';
import type { AsyncState } from '@/lib/useApi';

import { CardsOnTheWay, FindCard, useTotals, useWords, type View } from './FindCard';

export interface Lists {
  items: Shortlist[];
  /** Saved from a match before a save went into a list. */
  saved?: ExploreCard[];
}

interface Kept {
  key: string;
  card: ExploreCard | null;
  item: ShortlistItem | null;
}

/** Everybody once, in the order of the lists. */
export function everySaved(lists: Lists): Kept[] {
  const seen = new Map<string, Kept>();
  for (const item of lists.items.flatMap((list) => list.items)) if (item.creator) seen.set(item.creator.handle, seen.get(item.creator.handle) ?? { key: item.creator.handle, card: item.creator, item: null });
  for (const card of lists.saved ?? []) if (!seen.has(card.handle)) seen.set(card.handle, { key: card.handle, card, item: null });
  return [...seen.values()];
}

/** "Saved": everybody, or one of the shop's own lists. */
export function Saved({ lists, listId, onList, view, actions }: { lists: AsyncState<Lists>; listId: string; onList: (id: string) => void; view: View; actions: CreatorActions }) {
  const { t, num } = useSums();
  const words = useWords();
  const [naming, setNaming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [name, setName] = useState('');
  const [error, setError] = useState<unknown>(null);
  const all = lists.data?.items ?? [];
  const active = all.find((list) => list.id === listId);
  const kept: Kept[] = !lists.data ? [] : active ? active.items.map((item) => ({ key: item.id, card: item.creator, item })) : everySaved(lists.data);
  const totals = useTotals(kept.flatMap(({ card }) => (card?.prices ? [card.prices] : [])), view.goal);

  async function run(work: () => Promise<unknown>) {
    setError(null);
    try {
      await work();
      lists.reload();
    } catch (caught) {
      setError(caught);
    }
  }

  function create(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      const made = await api.post<Shortlist>('/shortlists', { name });
      setName('');
      setNaming(false);
      onList(made.id);
    });
  }

  if (lists.error && !lists.data) return <ErrorState error={lists.error} onRetry={lists.reload} />;
  if (!lists.data) return <CardsOnTheWay />;
  const chip = (id: string, label: string) => (
    <button key={id} type="button" aria-pressed={id === (active?.id ?? '')} onClick={() => onList(id)}>
      {label}
    </button>
  );
  return (
    <div className="sf-block" data-testid="find-saved">
      <div className="sl-chips" role="group" aria-label={t('s.find.lists')}>
        {chip('', t('mv.x.all'))}
        {all.map((list) => chip(list.id, `${list.name} (${num(list.items.length)})`))}
        <button type="button" aria-expanded={naming} onClick={() => setNaming(!naming)}>
          {t('s.find.newList')}
        </button>
      </div>
      {naming ? (
        <form className="sl-inline" onSubmit={create}>
          <input className="sf-input" value={name} maxLength={80} required autoFocus aria-label={t('hire.ex.newList')} placeholder={t('hire.ex.newList')} onChange={(event) => setName(event.target.value)} />
          <button type="submit" className="sf-btn sf-btn--main">
            {t('hire.ex.create')}
          </button>
        </form>
      ) : null}
      {error ? <ErrorState error={error} /> : null}
      {kept.length ? (
        <div className="sl-cards">
          {kept.map(({ key, card, item }) => {
            const remove =
              active && item ? (
                <button type="button" className="sf-link" onClick={() => void actions.removeFromList(active, item)}>
                  {t('mv.l.removeFrom', { list: active.name })}
                </button>
              ) : null;
            if (!card) {
              return (
                <div key={key} className="sl-creator sl-gone">
                  <span className="sf-soft">{t('hire.ex.gone')}</span>
                  {item && actions.problem(item.id) ? <ErrorState error={actions.problem(item.id)} /> : null}
                  {remove}
                </div>
              );
            }
            return <FindCard key={key} subject={{ creator: fromExplore(card), saved: true, list: active }} actions={actions} view={view} totals={totals} {...words(card)} footer={remove} />;
          })}
        </div>
      ) : (
        <Nothing title={t(active ? 's.find.none.list' : 's.find.none.saved')} hint={t('s.find.none.savedHint')} />
      )}
      {active ? (
        <button type="button" className="sf-link" onClick={() => setDeleting(true)}>
          {t('hire.ex.delete')}
        </button>
      ) : null}
      {deleting && active ? (
        <Modal label={t('mv.l.deleteTitle', { list: active.name })} className="mv-sheet" onClose={() => setDeleting(false)}>
          <div className="mv-sheet__box" data-testid="shortlist-delete">
            <h2>{t('mv.l.deleteTitle', { list: active.name })}</h2>
            <p className="mv-soft">{active.items.length ? t('mv.l.deleteBody', { n: num(active.items.length) }) : t('mv.l.deleteEmpty')}</p>
            <button
              type="button"
              className="mv-btn mv-btn--main"
              onClick={() => {
                setDeleting(false);
                onList('');
                void run(() => api.delete(`/shortlists/${active.id}`));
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
    </div>
  );
}
