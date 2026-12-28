'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';

import type { CreatorActions, Subject } from '@/components/market-v2/actions';
import { CardSkeletons, CreatorCardV2 } from '@/components/market-v2/CreatorCardV2';
import type { Comparing } from '@/components/market-v2/ExploreGrid';
import { Card, EmptyState, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import type { FeedPosition } from '@/lib/discovery';
import type { StringKey } from '@/lib/i18n';
import { fromFeed } from '@/lib/market-v2';
import { formatPaisa } from '@/lib/money';
import {
  feedPath,
  kindLine,
  reasonText,
  SELLER_CARD_EVENTS,
  SELLER_HIDE_REASONS,
  SHOP_FIELD_HREF,
  type Completeness,
  type SellerFeedItem,
  type SellerFeedPage,
  type SellerHideReason,
  type SellerSurface,
} from '@/lib/seller-feed';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';
import { codeText } from '@/lib/words';

import { useDiscoveryEvents } from './useDiscoveryEvents';

type Events = ReturnType<typeof useDiscoveryEvents>;

/**
 * M1/M3/M4: the seller's Creators feed: cards matched to what the shop sells, each with its
 * first reason; more load on scroll, 20 at a time. Impressions count once a card is half
 * visible for a second. Under them who follows the shop, how complete its profile is and
 * how matching works.
 */
export function SellerFeed({
  surface,
  actions,
  format,
  compare,
}: {
  surface: SellerSurface;
  actions: CreatorActions;
  format?: string | null;
  compare?: Comparing;
}) {
  const { t } = useSession();
  const events = useDiscoveryEvents(SELLER_CARD_EVENTS);
  const first = useApi<SellerFeedPage>(feedPath(surface));
  const [more, setMore] = useState<SellerFeedPage[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const sentinel = useRef<HTMLDivElement | null>(null);
  const pages = first.data ? [first.data, ...more] : [];
  const next = pages.at(-1)?.next_cursor ?? null;

  useEffect(() => {
    const node = sentinel.current;
    if (!node || !next || typeof IntersectionObserver === 'undefined') return undefined;
    const observer = new IntersectionObserver((entries) => {
      if (!entries.some((e) => e.isIntersecting) || loading) return;
      setLoading(true);
      api
        .get<SellerFeedPage>(feedPath(surface, next))
        .then((page) => setMore((current) => [...current, page]))
        .catch(setError)
        .finally(() => setLoading(false));
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, [next, surface, loading]);

  const items = pages.flatMap((page) => page.items.map((item) => ({ item, page })));
  const creators = items.filter(({ item }) => item.kind !== 'BENCHMARK' && item.creator);
  return (
    <div className="mv-block" data-testid="seller-feed">
      {first.error ? <ErrorState error={first.error} onRetry={first.reload} /> : null}
      {error ? <ErrorState error={error} /> : null}
      {/* S3: card-shaped placeholders, the height of a creator card. */}
      {!first.data && !first.error ? <CardSkeletons /> : null}
      {first.data && !creators.length ? (
        <Card>
          <EmptyState icon="search" title={t(`sf.empty.${surface}` as StringKey)} />
        </Card>
      ) : null}
      {creators.length ? (
        <div className="mv-cards">
          {creators.map(({ item, page }) => (
            <FeedCard
              key={`${page.request_id}:${item.creator!.creator_tenant_id}`}
              item={item}
              where={{ surface: page.event_surface, request_id: page.request_id, position: item.position }}
              events={events}
              actions={actions}
              format={format}
              compare={compare}
            />
          ))}
        </div>
      ) : null}
      {next ? <div ref={sentinel} style={{ height: 1 }} aria-hidden="true" /> : null}
      {next ? (
        <button type="button" className="mv-btn" disabled={loading} onClick={() => sentinel.current?.scrollIntoView()}>
          {t('sf.more')}
        </button>
      ) : null}
      {items
        .filter(({ item }) => item.kind === 'BENCHMARK')
        .map(({ item, page }) => (
          <Benchmark key={`${page.request_id}:b${item.position}`} item={item} />
        ))}
      {/* S3: these wait for the feed, so nothing above them is pushed down. */}
      <aside className="mv-pair" aria-label={t('sf.rail.how')} hidden={!first.data && !first.error}>
        {first.data?.completeness ? <CompletenessCard meter={first.data.completeness} href={SHOP_FIELD_HREF} /> : null}
        <Card title={t('sf.rail.how')}>
          <p className="card__hint" style={{ margin: 0 }}>
            {t('sf.rail.howBody')}
          </p>
          {first.data?.followers ? (
            <p style={{ margin: '8px 0 0' }}>
              {first.data.followers === 1 ? t('sf.followYouOne') : t('sf.followYou', { n: first.data.followers })}
            </p>
          ) : null}
        </Card>
      </aside>
    </div>
  );
}

/** M8: "Matches get better when…": real fields only, not a game. */
export function CompletenessCard({ meter, href }: { meter: Completeness; href: string }) {
  const { t } = useSession();
  if (meter.done >= meter.total) return null;
  return (
    <Card title={t('sf.better', { done: meter.done, total: meter.total })}>
      <progress max={meter.total} value={meter.done} style={{ width: '100%' }} aria-label={t('sf.better', { done: meter.done, total: meter.total })} />
      <ul className="card__hint" style={{ margin: '8px 0', paddingLeft: 18 }}>
        {meter.missing.map((field) => (
          <li key={field}>{t(`sf.field.${field}` as StringKey)}</li>
        ))}
      </ul>
      <Link className="btn btn--sm" href={href}>
        {t('sf.fill')}
      </Link>
    </Card>
  );
}

/** What creators get in one of the shop's categories, from enough shops to name none. */
function Benchmark({ item }: { item: SellerFeedItem }) {
  const { t, locale } = useSession();
  const p = item.params;
  return (
    <p className="mv-hint">
      <strong>
        {t('sf.bench', {
          category: codeText(String(p.category ?? ''), locale),
          low: formatPaisa(Number(p.low_paisa ?? 0), { locale }),
          high: formatPaisa(Number(p.high_paisa ?? 0), { locale }),
        })}
      </strong>{' '}
      {t('sf.benchHint', { n: Number(p.shops ?? 0) })}
    </p>
  );
}

/** The kinds whose own line says more than the first reason. */
const OWN_LINE = ['POST_SOLD', 'LOOKALIKE', 'FOLLOWING'];

/** One matched creator: the card, and behind "Why this?" all reasons, follow, message and "Not interested". */
function FeedCard({
  item,
  where,
  events,
  actions,
  format,
  compare,
}: {
  item: SellerFeedItem;
  where: FeedPosition;
  events: Events;
  actions: CreatorActions;
  format?: string | null;
  compare?: Comparing;
}) {
  const { t, locale } = useSession();
  const seen = item.creator!;
  const creator = fromFeed(seen);
  const subject: Subject = { creator, where, listingId: item.invite_listing_id, saved: Boolean(item.saved) };
  const [following, setFollowing] = useState(Boolean(item.following));
  const [more, setMore] = useState(false);
  const [hiding, setHiding] = useState(false);
  const [hidden, setHidden] = useState(false);
  const reasons = (item.why ?? []).map((reason) => ({ code: reason.code, text: reasonText(reason, t as never, locale) })).filter((one) => one.text);
  const first = reasons.find((one) => one.code !== 'MATCH')?.text;
  const opened = () => events.track({ type: 'open', creator_tenant_id: seen.creator_tenant_id, ...where });

  if (hidden) {
    return (
      <div className="mv-card mv-gone" role="status">
        <span className="mv-soft">{t('sf.hidden')}</span>
        <button type="button" className="mv-btn" onClick={() => void actions.act(subject, 'unhide').then((ok) => ok && setHidden(false))}>
          {t('sf.undo')}
        </button>
      </div>
    );
  }

  async function hide(reason: SellerHideReason) {
    if (!(await actions.act(subject, 'hide', { reason }))) return;
    setHiding(false);
    setHidden(true);
  }

  return (
    <CreatorCardV2
      cardRef={events.watch(seen.creator_tenant_id, where)}
      onOpen={opened}
      subject={subject}
      actions={actions}
      format={format}
      quote
      why={OWN_LINE.includes(item.kind) || !first ? kindLine(item, t as never, locale) : first}
      compare={compare ? { on: compare.has(creator.handle), full: compare.full, toggle: () => compare.toggle(creator) } : undefined}
      footer={
        <div className="mv-morepart">
          <button
            type="button"
            className="mv-link"
            aria-expanded={more}
            onClick={() => {
              setMore(!more);
              if (!more) opened();
            }}
          >
            {t('mv.why')}
          </button>
          {more ? (
            <div data-testid="why-this">
              <ul>
                {item.explore ? <li>{t('sf.explore')}</li> : null}
                {reasons.map((reason) => (
                  <li key={reason.code}>{reason.text}</li>
                ))}
              </ul>
              {hiding ? (
                <div className="mv-morepart__pick" role="group" aria-label={t('sf.hideTitle')}>
                  <b>{t('sf.hideTitle')}</b>
                  {SELLER_HIDE_REASONS.map((reason) => (
                    <button key={reason} type="button" className="mv-btn" onClick={() => void hide(reason)}>
                      {t(`sf.hide.${reason}`)}
                    </button>
                  ))}
                  <button type="button" className="mv-link" onClick={() => setHiding(false)}>
                    {t('sf.cancel')}
                  </button>
                </div>
              ) : (
                <div className="mv-morepart__row">
                  <button
                    type="button"
                    className="mv-btn"
                    aria-pressed={following}
                    onClick={() => void actions.act(subject, following ? 'unfollow' : 'follow').then((ok) => ok && setFollowing(!following))}
                  >
                    {t(following ? 'sf.following' : 'sf.follow')}
                  </button>
                  <Link
                    className="mv-btn"
                    href={`/creators/inbox?creator=${encodeURIComponent(creator.handle)}`}
                    onClick={() => void actions.act(subject, 'message')}
                  >
                    {t('sf.message')}
                  </Link>
                  <button type="button" className="mv-btn" onClick={() => setHiding(true)}>
                    {t('sf.hide')}
                  </button>
                </div>
              )}
            </div>
          ) : null}
        </div>
      }
    />
  );
}
