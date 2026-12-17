'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';

import { Card, Chip, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import type { FeedPosition } from '@/lib/discovery';
import type { StringKey } from '@/lib/i18n';
import { formatPaisa } from '@/lib/money';
import {
  feedPath,
  followersLabel,
  kindLine,
  reasonText,
  SELLER_CARD_EVENTS,
  SELLER_HIDE_REASONS,
  SHOP_FIELD_HREF,
  type Completeness,
  type SellerAction,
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
 * M1/M3/M4: the seller's Creators feed: one column of creator cards matched to what the
 * shop sells, each with reason chips and a "Why this?" panel, and a right rail (who
 * follows the shop, how complete the profile is, how matching works). More loads on
 * scroll, 20 at a time. Impressions count once a card is half visible for a second.
 */
export function SellerFeed({ surface }: { surface: SellerSurface }) {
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
  return (
    <div className="feedlayout" data-testid="seller-feed">
      <div className="feedlayout__main stack">
        {first.error ? <ErrorState error={first.error} onRetry={first.reload} /> : null}
        {error ? <ErrorState error={error} /> : null}
        {/* S3: card-shaped placeholders, the height of a match card. */}
        {!first.data && !first.error
          ? [0, 1].map((i) => (
              <div key={i} className="card card__body feedskeleton" aria-hidden={i > 0 ? true : undefined}>
                <LoadingBlock rows={4} columns={2} />
              </div>
            ))
          : null}
        {first.data && items.length === 0 ? (
          <Card>
            <EmptyState icon="search" title={t(`sf.empty.${surface}` as StringKey)} />
          </Card>
        ) : null}
        {items.map(({ item, page }) =>
          item.kind === 'BENCHMARK' ? (
            <BenchmarkCard key={`${page.request_id}:b${item.position}`} item={item} />
          ) : item.creator ? (
            <CreatorMatchCard
              key={`${page.request_id}:${item.creator.creator_tenant_id}`}
              item={item}
              hasListing={page.has_listing}
              where={{ surface: page.event_surface, request_id: page.request_id, position: item.position }}
              events={events}
            />
          ) : null,
        )}
        {next ? <div ref={sentinel} style={{ height: 1 }} aria-hidden="true" /> : null}
        {next ? (
          <button type="button" className="btn" disabled={loading} onClick={() => sentinel.current?.scrollIntoView()}>
            {t('sf.more')}
          </button>
        ) : null}
      </div>
      {/* S3: the rail waits for the feed, so on a phone (rail under the feed) nothing is pushed down. */}
      <aside className="feedlayout__rail stack" aria-label={t('sf.rail.how')} hidden={!first.data && !first.error}>
        {first.data?.followers ? (
          <Card>
            <p style={{ margin: 0 }}>
              {first.data.followers === 1 ? t('sf.followYouOne') : t('sf.followYou', { n: first.data.followers })}
            </p>
          </Card>
        ) : null}
        {first.data?.completeness ? <CompletenessCard meter={first.data.completeness} href={SHOP_FIELD_HREF} /> : null}
        <Card title={t('sf.rail.how')}>
          <p className="card__hint" style={{ margin: 0 }}>
            {t('sf.rail.howBody')}
          </p>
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

function BenchmarkCard({ item }: { item: SellerFeedItem }) {
  const { t, locale } = useSession();
  const p = item.params;
  return (
    <Card>
      <p style={{ margin: 0 }}>
        <strong>
          {t('sf.bench', {
            category: codeText(String(p.category ?? ''), locale),
            low: formatPaisa(Number(p.low_paisa ?? 0), { locale }),
            high: formatPaisa(Number(p.high_paisa ?? 0), { locale }),
          })}
        </strong>
      </p>
      <p className="card__hint" style={{ margin: '4px 0 0' }}>
        {t('sf.benchHint', { n: Number(p.shops ?? 0) })}
      </p>
    </Card>
  );
}

export function CreatorMatchCard({
  item,
  hasListing,
  where,
  events,
}: {
  item: SellerFeedItem;
  hasListing: boolean;
  where: FeedPosition;
  events: Events;
}) {
  const { t, locale } = useSession();
  const creator = item.creator!;
  const [saved, setSaved] = useState(Boolean(item.saved));
  const [following, setFollowing] = useState(Boolean(item.following));
  const [invited, setInvited] = useState(false);
  const [why, setWhy] = useState(false);
  const [hiding, setHiding] = useState(false);
  const [hidden, setHidden] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const listingTitle = String(item.params.listing_title ?? '');

  async function act(action: SellerAction, extra: Record<string, unknown> = {}) {
    setError(null);
    try {
      await api.post('/discovery/seller/actions', {
        action,
        creator_tenant_id: creator.creator_tenant_id,
        surface: where.surface,
        request_id: where.request_id,
        position: where.position,
        ...extra,
      });
      return true;
    } catch (caught) {
      setError(caught);
      return false;
    }
  }

  if (hidden) {
    return (
      <Card>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', justifyContent: 'space-between' }}>
          <span className="card__hint">{t('sf.hidden')}</span>
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => void act('unhide').then((ok) => ok && setHidden(false))}
          >
            {t('sf.undo')}
          </button>
        </div>
      </Card>
    );
  }

  const main = [...creator.channels].sort((a, b) => b.followers - a.followers)[0];
  return (
    <div ref={events.watch(creator.creator_tenant_id, where)} data-testid="creator-match">
      <Card
        title={creator.name}
        hint={`@${creator.handle} · ${t('sf.level', { n: creator.level })}${main ? ` · ${t('sf.followers', { n: followersLabel(main.followers) })}` : ''}`}
        actions={item.explore ? <Chip label={t('sf.explore')} /> : null}
      >
        {error ? <ErrorState error={error} /> : null}
        <p style={{ margin: '0 0 6px' }}>
          <strong>{kindLine(item, t as never)}</strong>
        </p>
        {item.chips?.length ? (
          <div className="chiprow" style={{ marginBottom: 8 }}>
            {(item.why ?? []).slice(0, 3).map((reason) => (
              <Chip key={reason.code} label={reasonText(reason, t as never, locale)} tone="good" />
            ))}
          </div>
        ) : null}
        {creator.niches.length ? <p className="card__hint" style={{ margin: '0 0 8px' }}>{creator.niches.map((n) => codeText(n, locale)).join(' · ')}</p> : null}
        <button
          type="button"
          className="btn btn--ghost btn--sm"
          aria-expanded={why}
          onClick={() => {
            setWhy(!why);
            if (!why) events.track({ type: 'open', creator_tenant_id: creator.creator_tenant_id, ...where });
          }}
        >
          {t('sf.whyThis')}
        </button>
        {why ? (
          <ul className="card__hint" style={{ margin: '6px 0', paddingLeft: 18 }} data-testid="why-this">
            {(item.why ?? []).map((reason) => (
              <li key={reason.code}>{reasonText(reason, t as never, locale)}</li>
            ))}
          </ul>
        ) : null}
        {hiding ? (
          <div style={{ display: 'grid', gap: 6, marginTop: 8 }} role="group" aria-label={t('sf.hideTitle')}>
            <span className="card__hint">{t('sf.hideTitle')}</span>
            {SELLER_HIDE_REASONS.map((reason: SellerHideReason) => (
              <button
                key={reason}
                type="button"
                className="btn btn--sm"
                onClick={() =>
                  void act('hide', { reason }).then((ok) => {
                    if (ok) {
                      setHiding(false);
                      setHidden(true);
                    }
                  })
                }
              >
                {t(`sf.hide.${reason}`)}
              </button>
            ))}
            <button type="button" className="btn btn--ghost btn--sm" onClick={() => setHiding(false)}>
              {t('sf.cancel')}
            </button>
          </div>
        ) : (
          <div className="toolbar" style={{ marginTop: 8 }}>
            {hasListing && item.invite_listing_id ? (
              <button
                type="button"
                className="btn btn--primary btn--sm"
                disabled={invited}
                onClick={() =>
                  void act('invite', { listing_id: item.invite_listing_id }).then((ok) => ok && setInvited(true))
                }
              >
                {invited ? t('sf.invited') : listingTitle ? t('sf.inviteTo', { listing: listingTitle }) : t('sf.invite')}
              </button>
            ) : (
              <Link className="btn btn--primary btn--sm" href="/creators/deals/new">
                {t('sf.postListing')}
              </Link>
            )}
            <Link
              className="btn btn--sm"
              href={`/creators/inbox?creator=${encodeURIComponent(creator.handle)}`}
              onClick={() => void act('message')}
            >
              {t('sf.message')}
            </Link>
            <button
              type="button"
              className="btn btn--sm"
              aria-pressed={saved}
              onClick={() => void act(saved ? 'unsave' : 'save').then((ok) => ok && setSaved(!saved))}
            >
              {saved ? t('sf.saved') : t('sf.save')}
            </button>
            <button
              type="button"
              className="btn btn--sm"
              aria-pressed={following}
              onClick={() => void act(following ? 'unfollow' : 'follow').then((ok) => ok && setFollowing(!following))}
            >
              {following ? t('sf.following') : t('sf.follow')}
            </button>
            <button type="button" className="btn btn--ghost btn--sm" onClick={() => setHiding(true)}>
              {t('sf.hide')}
            </button>
          </div>
        )}
      </Card>
    </div>
  );
}

/** M1: Seller Home shows the top 3 with "See all". */
export function SellerFeedTop() {
  const { t } = useSession();
  const events = useDiscoveryEvents(SELLER_CARD_EVENTS);
  const page = useApi<SellerFeedPage>(feedPath('home'));
  if (!page.data || page.data.items.length === 0) return null;
  return (
    <section className="card card__body homeblock" data-testid="home-seller-feed">
      <div className="homeblock__head">
        <h2 className="card__title">{t('sf.homeTitle')}</h2>
        <Link href="/creators/explore">{t('sf.seeAll')}</Link>
      </div>
      <div className="stack">
        {page.data.items
          .filter((item) => item.creator)
          .map((item) => (
            <CreatorMatchCard
              key={item.creator!.creator_tenant_id}
              item={item}
              hasListing={page.data!.has_listing}
              where={{ surface: 'seller_home', request_id: page.data!.request_id, position: item.position }}
              events={events}
            />
          ))}
      </div>
    </section>
  );
}
