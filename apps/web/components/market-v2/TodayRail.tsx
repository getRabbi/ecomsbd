'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import dynamic from 'next/dynamic';
import { useState, useSyncExternalStore, type ReactNode } from 'react';

import { api } from '@/lib/api';
import { cardWords, firstName, markSeen, railCards, readSeen, SEEN_KEY, type TodayAnswer, type TodayCard } from '@/lib/market-v2';
import { readPref, writePref } from '@/lib/prefs';
import { useSession } from '@/lib/session';

import { Face, Photo } from './Face';
import { Line, PLUS } from './icons';

// The viewer and the form load when somebody opens them.
const TodayViewer = dynamic(() => import('./TodayViewer').then((m) => m.TodayViewer), { ssr: false });
const TodayComposer = dynamic(() => import('./TodayComposer').then((m) => m.TodayComposer), { ssr: false });

const ARC = 'M7 25v-4C7 0 49 0 49 21v4';

function Arc({ look }: { look: 'new' | 'seen' | 'add' }) {
  return (
    <svg className="mv-arc" data-look={look} width="56" height="24" viewBox="0 0 56 24" fill="none" strokeWidth="5" aria-hidden="true">
      <path d={ARC} />
    </svg>
  );
}

/** The state of the shop's own card, under its line. */
const ownLabel = (state: string | null) => (state === 'HELD' ? 'mv.today.yoursHeld' : state === 'REMOVED' ? 'mv.today.yoursRemoved' : 'mv.today.yours');

function useSeen(): Record<string, number> {
  const raw = useSyncExternalStore(
    (change) => {
      window.addEventListener('storage', change);
      window.addEventListener('ecomsbd:prefs', change);
      return () => {
        window.removeEventListener('storage', change);
        window.removeEventListener('ecomsbd:prefs', change);
      };
    },
    () => readPref(SEEN_KEY),
    () => null,
  );
  return readSeen(raw);
}

/** The words of the side's own card: a shop shows a product, a creator says they are free. */
const OWN = {
  SELLER: { title: 'mv.today.show', hint: 'mv.today.showHint', example: 'mv.c.line.eg' },
  CREATOR: { title: 'mv.today.free', hint: 'mv.today.freeHint', example: 'mv.c.line.freeEg' },
} as const;

/** What a side may attach to its own card: the shop a listing, the creator a package. */
export interface Attach {
  field: 'listing_id' | 'package_id';
  label: string;
  none: string;
  options: { id: string; label: string }[];
}

/**
 * Today: cards that live 24 hours, own first. "Seen" is known to this device only (D8).
 * Both sides use it: what a card's main button does is the page's (`renderAction`).
 */
export function TodayRail({
  side = 'SELLER',
  answer,
  title,
  note,
  attach,
  onAttachNeeded,
  onOpen,
  onChanged,
  renderAction,
}: {
  /** Who is looking, and may show a card of their own. */
  side?: keyof typeof OWN;
  answer: TodayAnswer<unknown>;
  title: string;
  note?: string;
  attach?: Attach | null;
  /** The form opens: now what can be attached is worth reading. */
  onAttachNeeded?: () => void;
  onOpen?: (card: TodayCard) => void;
  onChanged: () => void;
  renderAction: (card: TodayCard, close: () => void) => ReactNode;
}) {
  const { t, locale } = useSession();
  const seen = useSeen();
  const [gone, setGone] = useState<string[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [composing, setComposing] = useState(false);
  const own = OWN[side];
  const cards = railCards(answer.cards.filter((card) => !gone.includes(card.id)));
  const at = cards.findIndex((card) => card.id === open);
  if (!answer.enabled || (!cards.length && !answer.can_post)) return null;

  function show(index: number) {
    const card = cards[index];
    setOpen(card?.id ?? null);
    if (!card) return;
    writePref(SEEN_KEY, markSeen(readPref(SEEN_KEY), card.id));
    if (!card.mine) onOpen?.(card);
  }

  function remove(card: TodayCard) {
    setGone((ids) => [...ids, card.id]);
    setOpen(null);
  }

  return (
    <section className="mv-block" aria-label={title} data-testid="today-rail">
      <div className="mv-head mv-head--near">
        <h2>{title}</h2>
        <span className="mv-soft">{note ?? t('mv.today.gone')}</span>
      </div>
      <div className="mv-rail mv-rail--today">
        {answer.can_post ? (
          <div className="mv-today">
            <Arc look="add" />
            <button
              type="button"
              className="mv-today__add"
              onClick={() => {
                onAttachNeeded?.();
                setComposing(true);
              }}
              data-testid="today-add"
            >
              <span className="mv-round">
                <Line d={PLUS} size={22} width={2.6} />
              </span>
              <b>{t(own.title)}</b>
              <span>{t(own.hint)}</span>
            </button>
          </div>
        ) : null}
        {cards.map((card, index) => {
          const { line } = cardWords(card, t as never, locale);
          return (
            <div key={card.id} className="mv-today">
              <Arc look={seen[card.id] ? 'seen' : 'new'} />
              <button
                type="button"
                className="mv-tile"
                onClick={() => show(index)}
                aria-label={t('mv.today.open', { name: card.mine ? t('mv.today.yours') : card.by.name, line })}
                data-testid="today-card"
              >
                <Photo name={card.by.name} url={card.image_url} niche={card.by.category} eager={index < 4} />
                <span className="mv-shade" />
                {card.by.image_url && card.by.image_url !== card.image_url ? <Face name={card.by.name} url={card.by.image_url} size={38} /> : null}
                <span className="mv-tile__words">
                  <b>{line}</b>
                  <span>{card.mine ? t(ownLabel(card.state)) : firstName(card.by.name)}</span>
                </span>
              </button>
            </div>
          );
        })}
      </div>
      {at >= 0 ? (
        <TodayViewer
          cards={cards}
          at={at}
          onGo={show}
          onClose={() => setOpen(null)}
          renderAction={renderAction}
          onReport={async (card, reason) => {
            await api.post(`/market/today/${card.id}/report`, { reason });
            remove(card);
          }}
          onEnd={async (card) => {
            await api.post(`/market/today/${card.id}/end`);
            remove(card);
            onChanged();
          }}
        />
      ) : null}
      {composing ? (
        <TodayComposer
          title={t(own.title)}
          example={t(own.example)}
          kinds={answer.kinds}
          live={answer.cards.filter((card) => card.mine && (card.state === 'LIVE' || card.state === 'HELD')).length}
          max={answer.max_live}
          attach={attach ?? null}
          onClose={() => setComposing(false)}
          onPosted={() => {
            setComposing(false);
            onChanged();
          }}
        />
      ) : null}
    </section>
  );
}
