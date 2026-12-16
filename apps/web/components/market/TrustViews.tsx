'use client';

import { useState, type FormEvent } from 'react';

import { Card, Chip, EmptyState, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import type { StringKey } from '@/lib/i18n';
import {
  BADGES,
  MAX_TAGS,
  REVIEW_TAGS,
  TEXT_MAX,
  canSubmitReview,
  daysLeft,
  levelPercent,
  starLine,
  toggleTag,
  type CreatorTrust,
  type Leaderboard,
  type PendingReview,
  type ReviewView,
  type SellerTrust,
  type Side,
} from '@/lib/market-trust';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/**
 * V5 WP-M6.1 pieces shared by the Studio's "Level & reviews" page and the
 * seller's "Reviews & badges" page.
 */

function useDate() {
  const { locale } = useSession();
  return (iso: string | null | undefined) =>
    iso ? new Date(iso).toLocaleDateString(locale === 'bn' ? 'bn-BD' : 'en-GB') : '';
}

function dealTitle(locale: string, deal?: { title_en?: string | null; title_bn?: string | null }): string {
  if (!deal) return '';
  return (locale === 'bn' ? deal.title_bn : null) ?? deal.title_en ?? '';
}

function who(counterpart?: { name?: string; handle?: string | null }): string {
  if (!counterpart) return '';
  return counterpart.handle ? `${counterpart.name ?? ''} (@${counterpart.handle})` : (counterpart.name ?? '');
}

export function RatingLine({ rating, reviews }: { rating: string | null; reviews: number }) {
  const { t } = useSession();
  return (
    <p>
      <strong>{t('trust.rating')}: </strong>
      {rating ? t('trust.rating.value', { rating, count: reviews }) : t('trust.rating.none')}
    </p>
  );
}

// ------------------------------------------------------------- review form ---

export function ReviewForm({
  tags,
  path,
  subject,
  onDone,
  onCancel,
}: {
  tags: readonly string[];
  path: string;
  subject?: { contract_id: string };
  onDone: () => void;
  onCancel: () => void;
}) {
  const { t } = useSession();
  const [stars, setStars] = useState(0);
  const [picked, setPicked] = useState<string[]>([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!canSubmitReview(stars, text)) return;
    setBusy(true);
    setError(null);
    try {
      await api.post(path, {
        ...subject,
        stars,
        tags: picked,
        text: text.trim() || null,
      });
      onDone();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} style={{ display: 'grid', gap: 10, marginTop: 8 }}>
      {error ? <ErrorState error={error} /> : null}
      <div role="radiogroup" aria-label={t('trust.form.stars')} style={{ display: 'flex', gap: 4 }}>
        {[1, 2, 3, 4, 5].map((value) => (
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={stars === value}
            aria-label={`${value}`}
            className="btn btn--ghost btn--sm"
            style={{ fontSize: 20, lineHeight: 1 }}
            onClick={() => setStars(value)}
          >
            {value <= stars ? '★' : '☆'}
          </button>
        ))}
      </div>
      <div>
        <p className="card__hint">{t('trust.form.tags')}</p>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {tags.map((tag) => (
            <button
              key={tag}
              type="button"
              aria-pressed={picked.includes(tag)}
              className={picked.includes(tag) ? 'btn btn--sm btn--primary' : 'btn btn--sm'}
              disabled={!picked.includes(tag) && picked.length >= MAX_TAGS}
              onClick={() => setPicked((current) => toggleTag(tags, current, tag))}
            >
              {t(`trust.tag.${tag}` as StringKey)}
            </button>
          ))}
        </div>
      </div>
      <label style={{ display: 'grid', gap: 6 }}>
        <span>{t('trust.form.text')}</span>
        <textarea rows={3} maxLength={TEXT_MAX} value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      <p className="card__hint">{t('trust.form.final')}</p>
      <div style={{ display: 'flex', gap: 8 }}>
        <button className="btn btn--primary" type="submit" disabled={busy || !canSubmitReview(stars, text)}>
          {t('trust.form.send')}
        </button>
        <button className="btn btn--ghost" type="button" onClick={onCancel}>
          {t('trust.form.cancel')}
        </button>
      </div>
    </form>
  );
}

// ----------------------------------------------------------------- reviews ---

/** Deals open for this workspace's review, each with its form. */
export function PendingReviews({ side, onWritten }: { side: Side; onWritten: () => void }) {
  const { t, locale } = useSession();
  const pending = useApi<{ enabled: boolean; items: PendingReview[] }>('/market/reviews/pending');
  const [open, setOpen] = useState<string | null>(null);
  if (pending.error) return <ErrorState error={pending.error} onRetry={pending.reload} />;
  if (!pending.data) return null;
  if (!pending.data.enabled) {
    return (
      <Card title={t('trust.reviews.pending')}>
        <p className="card__hint">{t('trust.reviews.off')}</p>
      </Card>
    );
  }
  return (
    <Card title={t('trust.reviews.pending')}>
      {pending.data.items.length === 0 ? (
        <EmptyState title={t('trust.reviews.pendingEmpty')} />
      ) : (
        <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 12 }}>
          {pending.data.items.map((item) => (
            <li key={item.contract_id}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                <span>
                  <strong>{dealTitle(locale, item.deal)}</strong> · {who(item.counterpart)}
                  {' · '}
                  {t('trust.reviews.closes', { days: daysLeft(item.closes_at) })}
                </span>
                {open === item.contract_id ? null : (
                  <button className="btn btn--sm" type="button" onClick={() => setOpen(item.contract_id)}>
                    {t('trust.reviews.write')}
                  </button>
                )}
              </div>
              {open === item.contract_id ? (
                <ReviewForm
                  tags={REVIEW_TAGS[side]}
                  path="/market/reviews"
                  subject={{ contract_id: item.contract_id }}
                  onCancel={() => setOpen(null)}
                  onDone={() => {
                    setOpen(null);
                    pending.reload();
                    onWritten();
                  }}
                />
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function ReviewItem({ review }: { review: ReviewView }) {
  const { t, locale } = useSession();
  const date = useDate();
  return (
    <li style={{ display: 'grid', gap: 4 }}>
      <span>
        <span aria-label={`${review.stars}/5`}>{starLine(review.stars)}</span>
        {' · '}
        {dealTitle(locale, review.deal)}
        {review.counterpart ? ` · ${who(review.counterpart)}` : ''} · {date(review.submitted_at)}
      </span>
      {review.tags.length ? (
        <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {review.tags.map((tag) => (
            <Chip key={tag} label={t(`trust.tag.${tag}` as StringKey)} />
          ))}
        </span>
      ) : null}
      {review.text ? <span>“{review.text}”</span> : null}
      {review.text_masked ? <span className="card__hint">{t('trust.reviews.masked')}</span> : null}
      {review.revealed ? null : <span className="card__hint">{t('trust.reviews.blind')}</span>}
    </li>
  );
}

/** Remount (a new `key`) to read it again after a review was written. */
export function ReviewList({ scope }: { scope: 'given' | 'received' }) {
  const { t } = useSession();
  const reviews = useApi<{ items: ReviewView[] }>('/market/reviews', { scope });
  const title = scope === 'given' ? t('trust.reviews.given') : t('trust.reviews.received');
  const empty = scope === 'given' ? t('trust.reviews.givenEmpty') : t('trust.reviews.receivedEmpty');
  return (
    <Card title={title}>
      {reviews.error ? <ErrorState error={reviews.error} onRetry={reviews.reload} /> : null}
      {reviews.data && reviews.data.items.length === 0 ? <EmptyState title={empty} /> : null}
      {reviews.data?.items.length ? (
        <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 12 }}>
          {reviews.data.items.map((review) => (
            <ReviewItem key={review.id} review={review} />
          ))}
        </ul>
      ) : null}
    </Card>
  );
}

// ------------------------------------------------------------ level, badges ---

export function CreatorLevelCard({ trust }: { trust: CreatorTrust }) {
  const { t } = useSession();
  const date = useDate();
  const next = trust.progress.next;
  return (
    <Card
      title={`${t('trust.level', { level: trust.level })} · ${t(`trust.level.${trust.level_name}` as StringKey)}`}
      hint={trust.computed ? t('trust.nightly') : t('trust.notYet')}
    >
      <ul style={{ margin: 0, paddingLeft: 18 }}>
        {[1, 2, 3, 4]
          .filter((level) => level <= trust.level)
          .map((level) => (
            <li key={level}>{t(`trust.level.unlocks.${level}` as StringKey)}</li>
          ))}
      </ul>
      {next ? (
        <div style={{ marginTop: 12, display: 'grid', gap: 6 }}>
          <strong>
            {t('trust.level.next', { level: next.level, name: t(`trust.level.${next.name}` as StringKey) })}
          </strong>
          <div
            role="progressbar"
            aria-label={t(`trust.level.${next.name}` as StringKey)}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={levelPercent(trust.progress)}
            style={{ height: 8, borderRadius: 4, background: 'var(--stroke)', overflow: 'hidden' }}
          >
            <div style={{ width: `${levelPercent(trust.progress)}%`, height: '100%', background: 'var(--accent, #2f6fed)' }} />
          </div>
          <span>{t('trust.level.toGo', { count: next.delivered_to_go })}</span>
          <span>{t('trust.level.rate', { rate: Math.round(next.min_lower_bound * 100) })}</span>
          {next.max_upheld !== null ? <span>{t('trust.level.disputes', { count: next.max_upheld })}</span> : null}
        </div>
      ) : (
        <p>{t('trust.level.top')}</p>
      )}
      <p className="card__hint" style={{ marginTop: 8 }}>
        {t('trust.level.numbers', {
          delivered: trust.progress.delivered,
          failed: trust.progress.failed,
          upheld: trust.progress.upheld_disputes,
        })}
      </p>
      <RatingLine rating={trust.rating} reviews={trust.reviews} />
      {trust.history.length ? (
        <>
          <p>
            <strong>{t('trust.level.history')}</strong>
          </p>
          <ul style={{ margin: 0, paddingLeft: 18 }}>
            {trust.history.map((change) => (
              <li key={change.changed_at}>
                {t('trust.level.change', { from: change.from, to: change.to })} · {date(change.changed_at)}
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </Card>
  );
}

export function SellerBadgesCard({ trust }: { trust: SellerTrust }) {
  const { t } = useSession();
  const p = trust.progress;
  const minutes =
    p.FAST_REPLY.median_minutes === null
      ? t('trust.badge.noReply')
      : t('trust.badge.minutes', { minutes: Math.round(p.FAST_REPLY.median_minutes) });
  const how: Record<string, string> = {
    PAYS_ON_TIME: p.PAYS_ON_TIME.overdue_now
      ? t('trust.badge.how.PAYS_ON_TIME.overdue')
      : t('trust.badge.how.PAYS_ON_TIME', {
          done: p.PAYS_ON_TIME.on_time_statements,
          needed: p.PAYS_ON_TIME.needed,
          days: p.PAYS_ON_TIME.within_days,
        }),
    HIGH_DELIVERY: t('trust.badge.how.HIGH_DELIVERY', {
      parcels: p.HIGH_DELIVERY.parcels,
      needed: p.HIGH_DELIVERY.needed_parcels,
    }),
    FAST_REPLY: t('trust.badge.how.FAST_REPLY', {
      threads: p.FAST_REPLY.threads,
      needed: p.FAST_REPLY.needed_threads,
      minutes,
    }),
  };
  return (
    <Card title={t('trust.badges')} hint={trust.computed ? t('trust.nightly') : t('trust.notYet')}>
      <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 10 }}>
        {BADGES.map((badge) => (
          <li key={badge} style={{ display: 'grid', gap: 2 }}>
            <span>
              <Chip
                label={t(`trust.badge.${badge}` as StringKey)}
                tone={trust.badges.includes(badge) ? 'good' : 'neutral'}
              />
            </span>
            <span className="card__hint">{how[badge]}</span>
          </li>
        ))}
      </ul>
      {trust.delivered_rate_band ? <p>{t('trust.deliveredBand', { band: trust.delivered_rate_band })}</p> : null}
      <RatingLine rating={trust.rating} reviews={trust.reviews} />
    </Card>
  );
}

// ------------------------------------------------------------- leaderboard ---

export function LeaderboardCard() {
  const { t } = useSession();
  const board = useApi<Leaderboard>('/market/leaderboard');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function toggle(optIn: boolean) {
    setBusy(true);
    setError(null);
    try {
      await api.patch('/market/creator/profile', { leaderboard_opt_in: optIn });
      board.reload();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  const data = board.data;
  return (
    <Card
      title={t('trust.board.title')}
      hint={t('trust.board.hint')}
      actions={
        data ? (
          <button className="btn btn--sm" type="button" disabled={busy} onClick={() => void toggle(!data.opted_in)}>
            {data.opted_in ? t('trust.board.optOut') : t('trust.board.optIn')}
          </button>
        ) : null
      }
    >
      {board.error ? <ErrorState error={board.error} onRetry={board.reload} /> : null}
      {error ? <ErrorState error={error} /> : null}
      {data?.opted_in ? (
        <p>{data.me ? t('trust.board.mine', { rank: data.me.rank, of: data.me.of }) : t('trust.board.mineNone')}</p>
      ) : null}
      {data && data.entries.length === 0 ? <EmptyState title={t('trust.board.empty')} /> : null}
      {data?.entries.length ? (
        <ol style={{ margin: 0, paddingLeft: 22, display: 'grid', gap: 4 }}>
          {data.entries.map((entry) => (
            <li key={entry.handle}>
              <strong>{entry.display_name}</strong> @{entry.handle} · {t('trust.level', { level: entry.level })}
              {entry.orders_band ? ` · ${t('trust.board.orders', { band: entry.orders_band })}` : ''}
            </li>
          ))}
        </ol>
      ) : null}
    </Card>
  );
}
