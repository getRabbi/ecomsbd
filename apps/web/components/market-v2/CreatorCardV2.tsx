'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import Link from 'next/link';
import type { ReactNode, Ref } from 'react';

import { ErrorState } from '@/components/ui';
import { formatName, percent } from '@/lib/channel';
import { inDigits } from '@/lib/digits';
import type { StringKey } from '@/lib/i18n';
import { monthText, ratingText } from '@/lib/market-trust';
import { platformLabel, shortCount, shownPrice, TILE_FORMATS, type CreatorModel, type ReviewLine } from '@/lib/market-v2';
import { formatPaisa } from '@/lib/money';
import type { NetLocale } from '@/lib/network';
import { useSession } from '@/lib/session';
import { categoryText } from '@/lib/words';

import { InviteButton, type CreatorActions, type Subject } from './actions';
import { Photo } from './Face';
import { Bookmark, Line, PlatformMark, Star, TICK, VerifiedMark } from './icons';

export const creatorHref = (handle: string, packageId?: string) =>
  `/creators/profile?handle=${encodeURIComponent(handle)}${packageId ? `&package=${encodeURIComponent(packageId)}` : ''}`;

/** The short name of a format ("Reel"); the rest keep the rate card's own name. */
export function useFormatLabel(): (code: string) => string {
  const { t, locale } = useSession();
  return (code) =>
    (TILE_FORMATS as readonly string[]).includes(code) ? t(`mv.fmt.${code}` as StringKey) : formatName(code, locale as NetLocale);
}

/** "Electronics shop, Dec 2026": what a reader may know about who wrote it. */
export function useReviewer(): (review: Pick<ReviewLine, 'author_kind' | 'month'>) => string {
  const { t, locale } = useSession();
  return ({ author_kind: kind, month }) => {
    const by =
      kind.side === 'CREATOR'
        ? kind.category
          ? t('trust.by.creatorOf', { category: categoryText(kind.category, locale) })
          : t('trust.by.creator')
        : kind.category && kind.category !== 'OTHER'
          ? t('mv.shopOf', { category: t(`onb.category.${kind.category}` as StringKey) })
          : t('mv.shop');
    return `${by}, ${monthText(month, locale)}`;
  };
}

/** The numbers under a photo: followers, usual views, engagement. A missing one is left out (D1). */
export function Numbers({ creator }: { creator: CreatorModel }) {
  const { t, locale } = useSession();
  const cells: [StringKey, string][] = [];
  if (creator.followers) cells.push(['mv.followers', shortCount(creator.followers, locale)]);
  if (creator.views) cells.push(['mv.views', shortCount(creator.views, locale)]);
  if (creator.engagementBps) cells.push(['mv.eng', percent(creator.engagementBps, locale as NetLocale)]);
  if (!cells.length) return null;
  return (
    <div className="mv-numbers" style={{ gridTemplateColumns: `repeat(${cells.length}, minmax(0, 1fr))` }}>
      {cells.map(([label, value]) => (
        <span key={label}>
          <b>{value}</b>
          <span>{t(label)}</span>
        </span>
      ))}
    </div>
  );
}

/** ★ rating (n) · delivered band · on time; only what is known. */
export function TrustStrip({ creator }: { creator: CreatorModel }) {
  const { t, locale } = useSession();
  const rated = creator.rating && creator.reviews > 0;
  if (!rated && !creator.band && creator.onTimeBps === null) return null;
  return (
    <div className="mv-strip">
      {rated ? (
        <span className="mv-row">
          <Star />
          <b role="img" aria-label={t('mv.stars', { rating: ratingText(creator.rating ?? '', locale) })}>
            {ratingText(creator.rating ?? '', locale)}
          </b>
          ({inDigits(creator.reviews, locale)})
        </span>
      ) : null}
      {creator.band ? (
        <span>
          <b>{inDigits(creator.band, locale)}</b> {t('mv.delivered')}
        </span>
      ) : null}
      {creator.onTimeBps !== null ? (
        <span>
          <b>{percent(creator.onTimeBps, locale as NetLocale)}</b> {t('mv.onTime')}
        </span>
      ) : null}
    </div>
  );
}

/** "Women's fashion · audience in Dhaka". */
export function useWhere(): (creator: Pick<CreatorModel, 'niches' | 'districts'>) => string {
  const { t, locale } = useSession();
  return (creator) =>
    [
      creator.niches[0] ? categoryText(creator.niches[0], locale) : '',
      creator.districts[0] ? t('mv.audience', { place: creator.districts[0] }) : '',
    ]
      .filter(Boolean)
      .join(' · ');
}

export function SaveButton({ subject, actions, className }: { subject: Subject; actions: CreatorActions; className: string }) {
  const { t } = useSession();
  const saved = actions.isSaved(subject);
  return (
    <button
      type="button"
      className={className}
      aria-pressed={saved}
      aria-label={
        subject.list
          ? t('mv.l.removeName', { name: subject.creator.name, list: subject.list.name })
          : t(saved ? 'mv.savedName' : 'mv.saveName', { name: subject.creator.name })
      }
      onClick={() => void actions.toggleSave(subject)}
    >
      <Bookmark on={saved} />
    </button>
  );
}

/**
 * One creator, the same card on Home, Creators and "People also look at". Every number is
 * the API's; what is not known is not drawn, nor its label (D1).
 */
export function CreatorCardV2({
  subject,
  actions,
  format,
  why,
  quote = false,
  compare,
  footer,
  onOpen,
  cardRef,
}: {
  subject: Subject;
  actions: CreatorActions;
  /** The format picked on the tiles: the price box is about it. */
  format?: string | null;
  /** The first reason of the match, in words. */
  why?: string | null;
  /** The newest review's words (the Creators page). */
  quote?: boolean;
  compare?: { on: boolean; full: boolean; toggle: () => void };
  footer?: ReactNode;
  onOpen?: () => void;
  cardRef?: Ref<HTMLElement>;
}) {
  const { t, locale } = useSession();
  const formatLabel = useFormatLabel();
  const where = useWhere()(subject.creator);
  const reviewer = useReviewer();
  const { creator } = subject;
  const price = shownPrice(creator, format);
  const problem = actions.problem(creator.handle);
  return (
    <article className="mv-card" ref={cardRef} data-testid="creator-card" data-handle={creator.handle}>
      <div className="mv-card__photo">
        <Photo name={creator.name} url={creator.photo} niche={creator.niches[0]} />
        <span className="mv-shade" />
        {platformLabel(creator.platform) ? (
          <span className="mv-card__platform">
            <PlatformMark code={creator.platform} />
            {platformLabel(creator.platform)}
          </span>
        ) : null}
        <SaveButton subject={subject} actions={actions} className="mv-card__save" />
        <div className="mv-card__who">
          <span className="mv-card__names">
            <Link href={creatorHref(creator.handle)} className="mv-card__name" onClick={onOpen} data-testid="creator-card-open">
              <span>{creator.name}</span>
              {creator.verified ? <VerifiedMark label={t('mv.verified')} /> : null}
            </Link>
            {where ? <span className="mv-card__where">{where}</span> : null}
          </span>
          {price ? (
            <span className="mv-card__price">
              <span>{price.format ? formatLabel(price.format) : t('mv.from')}</span>
              <b>{price.paisa === null ? t('mv.notOffered') : formatPaisa(price.paisa, { locale })}</b>
            </span>
          ) : null}
        </div>
      </div>
      <div className="mv-card__body">
        <Numbers creator={creator} />
        <TrustStrip creator={creator} />
        {quote && creator.review ? (
          <p className="mv-quote">
            “{creator.review.text}” <span>{reviewer(creator.review)}</span>
          </p>
        ) : null}
        {why || compare ? (
          <div className="mv-card__why">
            {why ? (
              <span className="mv-why">
                <Line d={TICK} size={16} width={2.6} />
                {why}
              </span>
            ) : (
              <span />
            )}
            {compare ? (
              <label className="mv-check">
                <input
                  type="checkbox"
                  checked={compare.on}
                  disabled={!compare.on && compare.full}
                  onChange={compare.toggle}
                  aria-label={t('mv.x.compareName', { name: creator.name })}
                />
                {t('mv.x.compare')}
              </label>
            ) : null}
          </div>
        ) : null}
        {problem ? <ErrorState error={problem} /> : null}
        <div className="mv-card__actions">
          <Link href={creatorHref(creator.handle)} className="mv-btn" onClick={onOpen}>
            {t('mv.viewProfile')}
          </Link>
          <InviteButton subject={subject} actions={actions} testId="creator-card-invite" />
        </div>
        {footer}
      </div>
    </article>
  );
}

/** The space of three cards while the creators are on their way (nothing below moves). */
export function CardSkeletons({ n = 3 }: { n?: number }) {
  return (
    <div className="mv-cards" aria-hidden="true">
      {Array.from({ length: n }, (_, i) => (
        <span key={i} className="mv-card mv-card--wait skeleton" />
      ))}
    </div>
  );
}
