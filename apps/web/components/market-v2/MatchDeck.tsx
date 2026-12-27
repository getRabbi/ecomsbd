'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import Link from 'next/link';
import { useState } from 'react';

import { ErrorState } from '@/components/ui';
import { inDigits } from '@/lib/digits';
import { fromFeed, matchPercent, nextIsToday, nextTime, shownPrice, type Matches, type MatchItem } from '@/lib/market-v2';
import { formatPaisa } from '@/lib/money';
import { reasonText } from '@/lib/seller-feed';
import { useSession } from '@/lib/session';

import { InviteButton, type CreatorActions, type Subject } from './actions';
import { creatorHref, useFormatLabel, useWhere } from './CreatorCardV2';
import { Photo } from './Face';
import { Line, TICK, VerifiedMark } from './icons';

const REASONS = 3;

/**
 * Today's matches, one at a time: Skip, Save or Invite. The dots are the real number of
 * them. At the end it says when new ones come; nothing counts down (D9).
 */
export function MatchDeck({ matches, actions }: { matches: Matches; actions: CreatorActions }) {
  const { t, locale } = useSession();
  const { items } = matches;
  // Opens at the first one the shop has not decided on; a reload does not start over.
  const [at, setAt] = useState(() => {
    const open = items.findIndex((item) => !item.passed && !item.saved && !item.invited);
    return open < 0 ? items.length : open;
  });
  if (!items.length) return null;

  const subjectOf = (item: MatchItem, position: number): Subject => ({
    creator: fromFeed(item.creator),
    where: { surface: matches.event_surface, request_id: item.request_id, position },
    listingId: item.invite_listing_id,
    saved: item.saved,
    invited: item.invited,
  });
  const item = items[at];

  return (
    <section className="mv-panel mv-deck" data-testid="match-deck">
      <div className="mv-head">
        <h2>{t('mv.m.title', { n: items.length })}</h2>
        <span className="mv-dots" role="img" aria-label={t('mv.m.at', { n: Math.min(at + 1, items.length), total: items.length })}>
          {items.map((one, i) => (
            <span key={one.creator.handle} data-on={i < at ? 'past' : i === at ? 'now' : undefined} />
          ))}
        </span>
      </div>
      {item ? (
        <Match key={item.creator.handle} item={item} subject={subjectOf(item, at + 1)} actions={actions} onNext={() => setAt((n) => n + 1)} />
      ) : (
        <div className="mv-deck__end" data-testid="match-end">
          <span className="mv-round mv-round--good">
            <Line d={TICK} size={30} width={2.6} />
          </span>
          <b>{t('mv.m.done', { n: items.length })}</b>
          <span className="mv-soft">{t(nextIsToday(matches.next_at) ? 'mv.m.later' : 'mv.m.tomorrow', { time: nextTime(matches.next_at, locale) })}</span>
          <button type="button" className="mv-btn" onClick={() => setAt(0)}>
            {t('mv.m.again')}
          </button>
        </div>
      )}
    </section>
  );
}

function Match({ item, subject, actions, onNext }: { item: MatchItem; subject: Subject; actions: CreatorActions; onNext: () => void }) {
  const { t, locale } = useSession();
  const formatLabel = useFormatLabel();
  const where = useWhere();
  const [busy, setBusy] = useState(false);

  async function decide(work: Promise<boolean>) {
    setBusy(true);
    const sent = await work;
    setBusy(false);
    if (sent) onNext();
  }

  const { creator } = subject;
  const price = shownPrice(creator);
  const pct = matchPercent(item);
  const place = where(creator);
  const title = String(item.params.listing_title ?? '');
  const reasons = item.why.filter((reason) => reason.code !== 'MATCH').map((reason) => reasonText(reason, t as never, locale)).filter(Boolean);
  const problem = actions.problem(creator.handle);
  return (
    <>
      <div className="mv-deck__one">
        <Link href={creatorHref(creator.handle)} className="mv-deck__photo" aria-label={creator.name}>
          <Photo name={creator.name} url={creator.photo} niche={creator.niches[0]} />
          {pct ? <span className="mv-pill mv-pill--good">{t('mv.m.pct', { n: pct })}</span> : null}
        </Link>
        <div className="mv-deck__facts">
          <div>
            <h3>
              {creator.name}
              {creator.verified ? <VerifiedMark label={t('mv.verified')} /> : null}
            </h3>
            {place ? <p className="mv-soft">{place}</p> : null}
            {title ? (
              <p className="mv-deck__for">
                {t('mv.m.for')} <b>{title}</b>
              </p>
            ) : null}
          </div>
          <ol className="mv-reasons">
            {reasons.slice(0, REASONS).map((reason, i) => (
              <li key={reason}>
                <span aria-hidden="true">{inDigits(i + 1, locale)}</span>
                {reason}
              </li>
            ))}
          </ol>
          {price?.paisa ? (
            <p className="mv-deck__price">
              {price.format ? t('mv.m.price', { format: formatLabel(price.format) }) : t('mv.from')} <b>{formatPaisa(price.paisa, { locale })}</b>
            </p>
          ) : null}
        </div>
      </div>
      {problem ? <ErrorState error={problem} /> : null}
      <div className="mv-deck__actions">
        <button type="button" className="mv-btn" disabled={busy} onClick={() => void decide(actions.act(subject, 'hide'))} data-testid="match-skip">
          {t('mv.skip')}
        </button>
        <button
          type="button"
          className="mv-btn"
          disabled={busy}
          aria-pressed={actions.isSaved(subject)}
          onClick={() => (actions.isSaved(subject) ? onNext() : void decide(actions.toggleSave(subject)))}
          data-testid="match-save"
        >
          {t(actions.isSaved(subject) ? 'mv.saved' : 'mv.save')}
        </button>
        <InviteButton subject={subject} actions={actions} className="mv-deck__main" testId="match-invite" onSent={onNext} />
      </div>
    </>
  );
}
