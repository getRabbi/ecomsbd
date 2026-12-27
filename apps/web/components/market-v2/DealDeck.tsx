'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import Link from 'next/link';
import { useState } from 'react';

import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { dealHref, type FeedPosition } from '@/lib/discovery';
import { inDigits } from '@/lib/digits';
import { nextIsToday, nextTime, type DealMatch, type DealMatches } from '@/lib/market-v2';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';

import { dealPay, shopHref, TakeButton, useDealReason, useDealTitle, useShopKind } from './DealCards';
import { Deck } from './Deck';
import { Photo } from './Face';

const REASONS = 3;

/** The creator's deals of the day, one at a time: Skip, Save or take it (D9). */
export function DealDeck({ matches }: { matches: DealMatches }) {
  const { t, locale } = useSession();
  const { items } = matches;
  // Opens at the first one not decided on; a reload does not start over.
  const [at, setAt] = useState(() => {
    const open = items.findIndex((item) => !item.passed && !item.saved && !item.taken);
    return open < 0 ? items.length : open;
  });
  // Saved here: the day's list still says it was not.
  const [saved, setSaved] = useState<string[]>([]);
  if (!items.length) return null;
  const item = items[at];
  return (
    <Deck
      testId="deal"
      title={t('mv.d.title', { n: items.length })}
      where={t('mv.d.at', { n: Math.min(at + 1, items.length), total: items.length })}
      ids={items.map((one) => one.deal.id)}
      at={at}
      next={t(nextIsToday(matches.next_at) ? 'mv.d.later' : 'mv.d.tomorrow', { time: nextTime(matches.next_at, locale) })}
      onAgain={() => setAt(0)}
    >
      {item ? (
        <OneDeal
          key={item.deal.id}
          item={item}
          where={{ surface: matches.event_surface, request_id: item.request_id, position: at + 1 }}
          saved={item.saved || saved.includes(item.deal.id)}
          onSaved={() => setSaved((ids) => [...ids, item.deal.id])}
          onNext={() => setAt((n) => n + 1)}
        />
      ) : null}
    </Deck>
  );
}

function OneDeal({ item, where, saved, onSaved, onNext }: { item: DealMatch; where: FeedPosition; saved: boolean; onSaved: () => void; onNext: () => void }) {
  const { t, locale } = useSession();
  const titleOf = useDealTitle();
  const kindOf = useShopKind();
  const reasonOf = useDealReason();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const { deal, shop } = item;
  const title = titleOf(deal);
  const place = [kindOf(shop?.category), shop?.city].filter(Boolean).join(' · ');
  const reasons = item.reason_chips.map(reasonOf).slice(0, REASONS);

  async function send(verb: 'hide' | 'save') {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/market/listings/${deal.id}/${verb}`, where);
      if (verb === 'save') onSaved();
      onNext();
    } catch (caught) {
      setError(caught);
      setBusy(false);
    }
  }

  return (
    <>
      <div className="mv-deck__one">
        <Link href={dealHref(deal.slug, where)} className="mv-deck__photo" aria-label={title}>
          <Photo name={title} url={deal.image_urls[0] ?? null} niche={deal.category} />
        </Link>
        <div className="mv-deck__facts">
          <div>
            <h3>{shop ? <Link href={shopHref(shop.id)}>{deal.seller_name}</Link> : deal.seller_name}</h3>
            {place ? <p className="mv-soft">{place}</p> : null}
            <p className="mv-deck__for">
              <b>{title}</b>
            </p>
          </div>
          <ol className="mv-reasons">
            {reasons.map((reason, i) => (
              <li key={reason}>
                <span aria-hidden="true">{inDigits(i + 1, locale)}</span>
                {reason}
              </li>
            ))}
          </ol>
          <p className="mv-deck__price">
            {t('mv.youGet')} <b className="mv-goodword">{formatPaisa(dealPay(deal), { locale })}</b> {t('mv.h.perDelivery')}
          </p>
        </div>
      </div>
      {error ? <ErrorState error={error} /> : null}
      <div className="mv-deck__actions">
        <button type="button" className="mv-btn" disabled={busy} onClick={() => void send('hide')} data-testid="deal-skip">
          {t('mv.skip')}
        </button>
        <button type="button" className="mv-btn" disabled={busy} aria-pressed={saved} onClick={() => (saved ? onNext() : void send('save'))} data-testid="deal-save">
          {t(saved ? 'mv.saved' : 'mv.save')}
        </button>
        <TakeButton deal={deal} where={where} taken={item.taken} className="mv-deck__main" />
      </div>
    </>
  );
}
