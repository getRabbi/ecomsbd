'use client';

import { useState, type FormEvent } from 'react';

import { Card, Chip, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import { count } from '@/lib/channel';
import { HIRE_REVIEW_TAGS } from '@/lib/hire-review';
import type { StringKey } from '@/lib/i18n';
import {
  BADGES,
  MAX_TAGS,
  REVIEW_TAGS,
  REPLY_MAX,
  REPORT_REASONS,
  SETTLED_REVIEWS,
  TEXT_MAX,
  canSubmitReview,
  daysLeft,
  levelPercent,
  monthText,
  pendingJobs,
  ratingText,
  starLine,
  toggleTag,
  type CardRating,
  type CreatorTrust,
  type Leaderboard,
  type PendingReviewsAnswer,
  type ReaderPage,
  type ReaderReview,
  type ReviewSummary,
  type ReviewView,
  type SellerTrust,
  type Side,
} from '@/lib/market-trust';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';
import { codeText } from '@/lib/words';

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

export function RatingLine({ rating, reviews }: { rating: string | null | undefined; reviews: number }) {
  const { t, locale } = useSession();
  return (
    <p>
      <strong>{t('trust.rating')}: </strong>
      {rating ? t('trust.rating.value', { rating: ratingText(rating, locale), count: count(reviews, locale) }) : t('trust.rating.none')}
    </p>
  );
}

function Stars({ stars }: { stars: number }) {
  const { t, locale } = useSession();
  return (
    <span role="img" aria-label={t('trust.stars.say', { n: count(stars, locale) })}>
      {starLine(stars)}
    </span>
  );
}

function Tags({ tags }: { tags: readonly string[] }) {
  const { t } = useSession();
  if (!tags.length) return null;
  return (
    <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
      {tags.map((tag) => (
        <Chip key={tag} label={t(`trust.tag.${tag}` as StringKey)} />
      ))}
    </span>
  );
}

/** "★ 4.8 (12)", with "New" below five reviews; nothing without a review. */
export function RatingBadge({ rating_avg, reviews }: CardRating) {
  const { t, locale } = useSession();
  if (!rating_avg || !reviews) return null;
  const rating = ratingText(rating_avg, locale);
  const n = count(reviews, locale);
  return (
    <span style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }} data-testid="rating-badge">
      <span role="img" aria-label={t('trust.rating.say', { rating, count: n })}>
        ★ {rating} ({n})
      </span>
      {reviews < SETTLED_REVIEWS ? <Chip label={t('trust.new')} /> : null}
    </span>
  );
}

// ------------------------------------------------- what others wrote, to read ---

function RatingSummary({ summary }: { summary: ReviewSummary }) {
  const { t, locale } = useSession();
  return (
    <div style={{ display: 'grid', gap: 10 }} data-testid="review-summary">
      <strong style={{ fontSize: 20 }}>
        <RatingBadge rating_avg={summary.rating_avg} reviews={summary.count} />
      </strong>
      <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 6, maxWidth: 360 }}>
        {[5, 4, 3, 2, 1].map((stars) => {
          const n = summary.bars[stars] ?? 0;
          return (
            <li key={stars} style={{ display: 'grid', gridTemplateColumns: '36px 1fr 36px', gap: 8, alignItems: 'center' }}>
              <span role="img" aria-label={t('trust.stars.say', { n: count(stars, locale) })}>
                {count(stars, locale)} ★
              </span>
              <span className="meter" aria-hidden="true">
                <span className="meter__fill" style={{ width: `${Math.round((n / summary.count) * 100)}%` }} />
              </span>
              <span>{count(n, locale)}</span>
            </li>
          );
        })}
      </ul>
      {summary.top_tags.length ? (
        <div>
          <p className="card__hint">{t('trust.mostSaid')}</p>
          <Tags tags={summary.top_tags.map(({ tag }) => tag)} />
        </div>
      ) : null}
    </div>
  );
}

function ReaderItem({ review }: { review: ReaderReview }) {
  const { t, locale } = useSession();
  const { side, category } = review.author_kind;
  const shop = side === 'SELLER';
  const kind = category && (shop ? t(`onb.category.${category}` as StringKey) : codeText(category, locale));
  const by = kind
    ? t(shop ? 'trust.by.shopOf' : 'trust.by.creatorOf', { category: kind })
    : t(shop ? 'trust.by.shop' : 'trust.by.creator');
  return (
    <li style={{ display: 'grid', gap: 4 }}>
      <span>
        <Stars stars={review.stars} /> · {by} · {monthText(review.month, locale)}
      </span>
      <Tags tags={review.tags} />
      {review.text ? <span className="breakall">“{review.text}”</span> : null}
      {review.text_hidden ? <span className="card__hint">{t('trust.textHidden')}</span> : null}
      {review.reply ? <Reply text={review.reply} /> : null}
    </li>
  );
}

/** What counts about one creator or shop: the average, the bars, then ten reviews at a time.
 * Give it a `key` of the path: another one starts at its first page. */
export function ReviewsBlock({ path }: { path: string }) {
  const { t } = useSession();
  const first = useApi<ReaderPage>(path);
  const [later, setLater] = useState<ReaderPage[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  if (!first.data) {
    return first.error ? <ErrorState error={first.error} onRetry={first.reload} /> : <LoadingBlock rows={3} columns={1} />;
  }
  if (!first.data.summary.count) return <EmptyState title={t('trust.rating.none')} />;
  const pages = [first.data, ...later];
  const cursor = pages[pages.length - 1]?.next_cursor;

  async function more() {
    setBusy(true);
    setError(null);
    try {
      const next = await api.get<ReaderPage>(path, { cursor });
      setLater((rows) => [...rows, next]);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ display: 'grid', gap: 16 }} data-testid="reviews-block">
      <RatingSummary summary={first.data.summary} />
      <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 14 }}>
        {pages.flatMap(({ items }, page) => items.map((review, at) => <ReaderItem key={`${page}-${at}`} review={review} />))}
      </ul>
      {error ? <ErrorState error={error} /> : null}
      {cursor ? (
        <div>
          <button type="button" className="btn" disabled={busy} onClick={() => void more()}>
            {t('trust.more')}
          </button>
        </div>
      ) : null}
    </div>
  );
}

// ---------------------------------------------------- a reply, and a report ---

function Reply({ text }: { text: string }) {
  const { t } = useSession();
  return (
    <span className="breakall" style={{ paddingLeft: 12, borderLeft: '3px solid var(--stroke)' }}>
      <span className="card__hint">{t('trust.reply.theirs')}:</span> “{text}”
    </span>
  );
}

/** Reply once or report once, for the reviewed side. */
function AnswerReview({ review, onChanged }: { review: ReviewView; onChanged: () => void }) {
  const { t } = useSession();
  const [open, setOpen] = useState<'reply' | 'report' | null>(null);
  const [text, setText] = useState('');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  if (!review.can_reply && !review.can_report) return null;

  function show(next: 'reply' | 'report') {
    setOpen(next);
    setText('');
    setError(null);
  }

  async function send(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post(
        `/market/reviews/${review.id}/${open}`,
        open === 'reply' ? { text: text.trim() } : { reason, note: text.trim() || null },
      );
      setOpen(null);
      onChanged();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  if (!open) {
    return (
      <span style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {review.can_reply ? (
          <button type="button" className="btn btn--sm" onClick={() => show('reply')}>
            {t('trust.reply')}
          </button>
        ) : null}
        {review.can_report ? (
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => show('report')}>
            {t('trust.report')}
          </button>
        ) : null}
      </span>
    );
  }
  const reply = open === 'reply';
  return (
    <form onSubmit={(event) => void send(event)} style={{ display: 'grid', gap: 10 }} data-testid={`review-${open}`}>
      {error ? <ErrorState error={error} /> : null}
      {reply ? null : (
        <fieldset style={{ border: 0, margin: 0, padding: 0, display: 'grid', gap: 6 }}>
          <legend>{t('trust.report.why')}</legend>
          {REPORT_REASONS.map((code) => (
            <label key={code} className="choice">
              <input type="radio" name={`report-${review.id}`} checked={reason === code} onChange={() => setReason(code)} />{' '}
              {t(`trust.report.${code}`)}
            </label>
          ))}
        </fieldset>
      )}
      <label style={{ display: 'grid', gap: 6 }}>
        <span>{t(reply ? 'trust.reply.text' : 'trust.report.note')}</span>
        <textarea rows={2} maxLength={REPLY_MAX} value={text} onChange={(event) => setText(event.target.value)} />
      </label>
      <p className="card__hint">{t(reply ? 'trust.reply.final' : 'trust.report.hint')}</p>
      <div style={{ display: 'flex', gap: 8 }}>
        <button type="submit" className="btn btn--primary btn--sm" disabled={busy || (reply ? !text.trim() : !reason)}>
          {t(reply ? 'trust.reply.send' : 'trust.report.send')}
        </button>
        <button type="button" className="btn btn--ghost btn--sm" onClick={() => setOpen(null)}>
          {t('trust.form.cancel')}
        </button>
      </div>
    </form>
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
  const { t, locale } = useSession();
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
            aria-label={t('trust.stars.say', { n: count(value, locale) })}
            className="btn btn--ghost btn--sm"
            style={{ fontSize: 24, lineHeight: 1, minWidth: 44, minHeight: 44 }}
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

/** Deals and hires open for this workspace's review, each with its form. */
export function PendingReviews({ side, onWritten }: { side: Side; onWritten: () => void }) {
  const { t, locale } = useSession();
  const pending = useApi<PendingReviewsAnswer>('/market/reviews/pending');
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
  const jobs = pendingJobs(pending.data);
  return (
    <Card title={t('trust.reviews.pending')}>
      {jobs.length === 0 ? (
        <EmptyState title={t('trust.reviews.pendingEmpty')} />
      ) : (
        <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 12 }} data-testid="reviews-pending">
          {jobs.map((job) => (
            <li key={job.id}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                <span>
                  <strong>{job.kind === 'HIRE' ? job.title : dealTitle(locale, job.deal)}</strong> · {who(job.counterpart)}
                  {' · '}
                  {t('trust.reviews.closes', { days: count(daysLeft(job.closes_at), locale) })}
                </span>
                {open === job.id ? null : (
                  <button className="btn btn--sm" type="button" onClick={() => setOpen(job.id)}>
                    {t('trust.reviews.write')}
                  </button>
                )}
              </div>
              {open === job.id ? (
                <ReviewForm
                  tags={(job.kind === 'HIRE' ? HIRE_REVIEW_TAGS : REVIEW_TAGS)[side]}
                  path={job.kind === 'HIRE' ? `/hires/${job.id}/review` : '/market/reviews'}
                  subject={job.kind === 'HIRE' ? undefined : { contract_id: job.id }}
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

/** One review for its two sides; the reviewed one can answer it (`onChanged` reads again). */
export function ReviewItem({ review, onChanged }: { review: ReviewView; onChanged: () => void }) {
  const { t, locale } = useSession();
  const date = useDate();
  return (
    <li style={{ display: 'grid', gap: 4 }}>
      <span>
        <Stars stars={review.stars} />
        {review.deal ? ` · ${dealTitle(locale, review.deal)}` : ''}
        {review.counterpart ? ` · ${who(review.counterpart)}` : ''} · {date(review.submitted_at)}
      </span>
      <Tags tags={review.tags} />
      {review.text ? <span className="breakall">“{review.text}”</span> : null}
      {review.moderation === 'TEXT_HIDDEN' ? <span className="card__hint">{t('trust.textHidden')}</span> : null}
      {review.moderation === 'REMOVED' ? <span className="card__hint">{t('trust.removed')}</span> : null}
      {review.text_masked || review.reply?.text_masked ? <span className="card__hint">{t('trust.reviews.masked')}</span> : null}
      {review.revealed ? null : <span className="card__hint">{t('trust.reviews.blind')}</span>}
      {review.reply ? <Reply text={review.reply.text} /> : null}
      {review.reported ? <span className="card__hint">{t('trust.reported')}</span> : null}
      <AnswerReview review={review} onChanged={onChanged} />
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
            <ReviewItem key={review.id} review={review} onChanged={reviews.reload} />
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
      <RatingLine rating={trust.rating_avg ?? trust.rating} reviews={trust.reviews} />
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
      <RatingLine rating={trust.rating_avg ?? trust.rating} reviews={trust.reviews} />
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
