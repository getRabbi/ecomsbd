'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import Link from 'next/link';
import { useState } from 'react';

import { Tabs } from '@/components/glass/Tabs';
import { ActionButton } from '@/components/glass/ActionButton';
import { LoadingMark } from '@/components/Loader';
import { InvitePanel } from '@/components/network/CreatorCards';
import { EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api, type Page } from '@/lib/api';
import { count } from '@/lib/channel';
import { featureOpen } from '@/lib/features';
import type { StringKey } from '@/lib/i18n';
import type { ListingView, MarketSettings } from '@/lib/market';
import type { ApplicationView, ThreadView } from '@/lib/market-deals';
import type { MoneySummary } from '@/lib/market-money';
import { formatPaisa } from '@/lib/money';
import { percent, type NetLocale } from '@/lib/network';
import type { AppNotification } from '@/lib/notifications';
import { activityItems, hrefFor } from '@/lib/notifications';
import { barHeights, change, needsToday, type NeedKey, type SellerOverview } from '@/lib/seller-overview';
import { useSession } from '@/lib/session';
import { profileCompleteness } from '@/lib/shop-profile';
import { useShop } from '@/lib/shop';
import type { OrderSummary } from '@/lib/types';
import { SHOWN, useApi } from '@/lib/useApi';

interface Pick {
  handle: string;
  name: string;
  level: number;
  niches: string[];
  audience_districts: string[];
  reason_chips: { code: string; en: string; bn: string }[];
  invite_capped: boolean;
}

/** P4 Seller Home blocks (SellerHome.dc.html), each from real data only (D13). */

export function useOverview(enabled: boolean, days: 7 | 30) {
  return useApi<SellerOverview>(enabled ? '/market/seller/overview' : null, { days });
}

function Delta({ now, before }: { now: number; before: number }) {
  const { t, locale } = useSession();
  const pct = change(now, before);
  if (pct === null) return <span className="delta delta--none">{t('sh.noCompare')}</span>;
  const tone = pct > 0 ? 'up' : pct < 0 ? 'down' : 'flat';
  return (
    <span className={`delta delta--${tone}`}>
      {pct > 0 ? '+' : ''}
      {count(pct, locale as NetLocale)}% {t('sh.vsBefore')}
    </span>
  );
}

/** "How creators are doing for you": 7 / 30 days, 4 tiles, bars, best creator. */
export function OverviewCard({ days, onDays, overview }: { days: 7 | 30; onDays: (d: 7 | 30) => void; overview: ReturnType<typeof useOverview> }) {
  const { t, locale } = useSession();
  const data = overview.data;
  const loc = locale as NetLocale;
  const heights = data ? barHeights(data.series) : [];
  return (
    <section className="card card__body homeblock" data-testid="home-overview">
      <div className="homeblock__head">
        <h2 className="card__title">{t('sh.overviewTitle')}</h2>
        <Link href={`/analytics?days=${days}`} data-testid="home-analytics-link">
          {t('an.seeAll')}
        </Link>
        <Tabs
          label={t('sh.period')}
          value={String(days) as '7' | '30'}
          onChange={(value) => onDays(value === '30' ? 30 : 7)}
          options={[
            { value: '7', label: t('sh.days7') },
            { value: '30', label: t('sh.days30') },
          ]}
          testId="overview-period"
        />
      </div>
      {overview.error ? <ErrorState error={overview.error} onRetry={overview.reload} /> : null}
      {/* S3: until the overview answers, the same boxes (4 tiles, bars, a line), never blank. */}
      {!data && !overview.error ? (
        <div data-testid="home-overview-skeleton" className="hasloadmark" aria-hidden="true">
          <LoadingMark />
          <div className="statgrid">
            {[0, 1, 2, 3].map((i) => (
              <div key={i} className="stat stat--skeleton">
                <span className="skeleton skeleton--text" />
                <span className="skeleton skeleton--value" />
              </div>
            ))}
          </div>
          <div className="bars bars--skeleton">
            {[30, 55, 40, 70, 45, 60, 35].map((h, i) => (
              <span key={i} className="bars__bar skeleton" style={{ height: `${h}%` }} />
            ))}
          </div>
          {/* The "best creator" line under the bars, so nothing below moves when it lands. */}
          <p className="homeblock__best homeblock__best--skeleton">
            <span className="skeleton skeleton--text" />
          </p>
        </div>
      ) : null}
      {data ? (
        <>
          <div className="statgrid">
            <Stat label={t('sh.orders')} value={count(data.current.orders, loc)} delta={<Delta now={data.current.orders} before={data.previous.orders} />} />
            <Stat label={t('sh.delivered')} value={count(data.current.delivered, loc)} delta={<Delta now={data.current.delivered} before={data.previous.delivered} />} />
            <Stat
              label={t('sh.rate')}
              value={data.current.delivery_rate_bps === null ? '—' : percent(data.current.delivery_rate_bps, locale)}
              delta={<span className="delta delta--none">{t('sh.rateHint')}</span>}
            />
            <Stat label={t('sh.toPay')} value={formatPaisa(data.to_pay_paisa, { locale })} delta={<span className="delta delta--none">{t('sh.toPayHint')}</span>} />
          </div>
          <div className="bars" role="img" aria-label={t('sh.barsLabel', { n: count(data.current.orders, loc) })}>
            {data.series.map((point, index) => (
              <span key={point.start} className="bars__bar" style={{ height: `${Math.max(heights[index] ?? 0, 3)}%` }} title={`${point.start}: ${point.orders}`} />
            ))}
          </div>
          {data.best ? (
            <p className="homeblock__best" data-testid="home-best">
              <span>
                {t('sh.best', { name: data.best.name || `@${data.best.handle ?? ''}`, n: count(data.best.orders, loc) })}
              </span>
              <Link href="/creators/inbox" className="btn btn--sm">
                {t('sh.sayThanks')}
              </Link>
            </p>
          ) : (
            <p className="card__hint">{t('sh.noOrdersYet')}</p>
          )}
        </>
      ) : null}
    </section>
  );
}

function Stat({ label, value, delta }: { label: string; value: string; delta: React.ReactNode }) {
  return (
    <div className="stat">
      <span className="tile__label">{label}</span>
      <span className="stat__value">{value}</span>
      {delta}
    </div>
  );
}

const NEED_LABEL: Record<NeedKey, { label: StringKey; action: StringKey }> = {
  ship: { label: 'sh.need.ship', action: 'sh.need.shipCta' },
  check: { label: 'sh.need.check', action: 'sh.need.checkCta' },
  requests: { label: 'sh.need.requests', action: 'sh.need.requestsCta' },
  statement: { label: 'sh.need.statement', action: 'sh.need.statementCta' },
  messages: { label: 'sh.need.messages', action: 'sh.need.messagesCta' },
};

/** "Needs you today": one row per open job with its action. */
export function NeedsToday({ money }: { money: MoneySummary | undefined }) {
  const { t, locale } = useSession();
  const loc = locale as NetLocale;
  const toShip = useApi<Page<OrderSummary>>('/orders', { via_creator: true, status: 'CONFIRMED', limit: 50 });
  const drafts = useApi<{ ready: number; needs_info: number }>('/chat-orders/summary');
  const requests = useApi<{ items: ApplicationView[] }>('/market/applications', { state: 'PENDING' });
  const threads = useApi<{ items: ThreadView[] }>('/market/threads');
  const ship = (toShip.data?.items ?? []).filter((order) => (order.fulfillment_state ?? 'NOT_BOOKED') === 'NOT_BOOKED').length;
  const due = (money?.statements.OPEN?.count ?? 0) + (money?.statements.OVERDUE?.count ?? 0);
  const unread = (threads.data?.items ?? []).reduce((sum, thread) => sum + (thread.unread ?? 0), 0);
  const check = (drafts.data?.ready ?? 0) + (drafts.data?.needs_info ?? 0);
  const rows = needsToday({ toCheck: check, toShip: ship, requests: requests.data?.items.length ?? 0, statementsDue: due, unread });
  const loading = !toShip.data && !toShip.error;
  return (
    <section className="card card__body homeblock" data-testid="home-needs">
      <div className="homeblock__head">
        <h2 className="card__title">{t('sh.needsTitle')}</h2>
        {rows.length ? <span className="statuschip">{t('sh.left', { n: count(rows.length, loc) })}</span> : null}
      </div>
      {toShip.error ? <ErrorState error={toShip.error} onRetry={toShip.reload} /> : null}
      {loading ? <LoadingBlock rows={3} columns={2} /> : toShip.error ? null : rows.length === 0 ? (
        <EmptyState title={t('sh.caughtUp')} hint={t('sh.caughtUpHint')} />
      ) : (
        <ul className="linklist">
          {rows.map((row) => (
            <li key={row.key} className="homestep homestep--row">
              <span className="homestep__text">
                <strong>{t(NEED_LABEL[row.key].label, { n: count(row.count, loc) })}</strong>
              </span>
              <Link href={row.href} className="btn btn--sm btn--primary">
                {t(NEED_LABEL[row.key].action)}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function reasonText(chip: Pick['reason_chips'][number], locale: string) {
  return locale === 'bn' ? chip.bn : chip.en;
}

function useInvite() {
  const [invited, setInvited] = useState<Record<string, true>>({});
  const [error, setError] = useState<unknown>(null);
  async function invite(listingId: string, handle: string, rethrow = false) {
    setError(null);
    try {
      await api.post('/market/invites', { listing_id: listingId, handle });
      setInvited((value) => ({ ...value, [`${listingId}:${handle}`]: true }));
    } catch (caught) {
      setError(caught);
      if (rethrow) throw caught;
    }
  }
  return { invited, error, invite };
}

function useSave() {
  const { t } = useSession();
  const [saved, setSaved] = useState<Record<string, true>>({});
  async function save(handle: string) {
    try {
      const lists = await api.get<{ items: { id: string }[] }>('/shortlists');
      const list = lists.items[0];
      if (list) await api.post(`/shortlists/${list.id}/items`, { handle });
      else await api.post('/shortlists', { name: t('hire.ex.lists'), handle });
      setSaved((value) => ({ ...value, [handle]: true }));
    } catch {
      /* the shortlist screen shows the real state */
    }
  }
  return { saved, save };
}

/** Featured: "Creators picked for {shop}", one large card at a time. */
export function FeaturedCreators({ listings, shop }: { listings: ListingView[] | null; shop: string }) {
  const { t, locale } = useSession();
  const { me } = useShop();
  // Q-7: the API picks the newest live deal, so this does not wait for the listings first.
  const picks = useApi<{ listing_id: string | null; items: Pick[] }>('/discovery/creators/recommended');
  const deal = listings?.find((item) => item.id === picks.data?.listing_id) ?? null;
  const [index, setIndex] = useState(0);
  const { invited, error, invite } = useInvite();
  const { saved, save } = useSave();
  const items = picks.data?.items ?? [];
  if (!picks.data && !picks.error && listings?.some((item) => item.status === 'ACTIVE')) {
    return (
      <section className="card card__body homeblock">
        <h2 className="card__title">{t('sh.featuredTitle', { shop })}</h2>
        <LoadingBlock rows={2} columns={3} />
      </section>
    );
  }
  if (!deal) return null;
  const at = Math.min(index, items.length - 1);
  const pick = items[at];
  if (!pick) return null;
  const title = (locale === 'bn' && deal.title_bn) || deal.title_en;
  const done = invited[`${deal.id}:${pick.handle}`];
  return (
    <section className="card card__body homeblock" data-testid="home-featured">
      <div className="homeblock__head">
        <h2 className="card__title">{t('sh.featuredTitle', { shop })}</h2>
        <div className="featured__nav">
          <button type="button" className="btn btn--sm btn--ghost" aria-label={t('sh.prev')} onClick={() => setIndex((at - 1 + items.length) % items.length)}>
            ‹
          </button>
          <span className="featured__dots" aria-hidden="true">
            {items.slice(0, 8).map((item, i) => (
              <span key={item.handle} className={`featured__dot${i === at ? ' featured__dot--on' : ''}`} />
            ))}
          </span>
          <button type="button" className="btn btn--sm btn--ghost" aria-label={t('sh.next')} onClick={() => setIndex((at + 1) % items.length)}>
            ›
          </button>
        </div>
      </div>
      {error ? <ErrorState error={error} /> : null}
      <div className="featured">
        <div className="featured__who">
          <span className="featured__avatar" aria-hidden="true">
            {(pick.name || pick.handle).slice(0, 1).toUpperCase()}
          </span>
          <div>
            <strong>{pick.name}</strong>
            <span className="table__sub">
              @{pick.handle}
              {pick.niches.length ? ` · ${pick.niches.slice(0, 2).join(', ')}` : ''}
              {pick.audience_districts.length ? ` · ${pick.audience_districts[0]}` : ''}
            </span>
          </div>
        </div>
        {pick.reason_chips.length ? (
          <div>
            <span className="tile__label">{t('sh.whyPicked', { name: pick.name || pick.handle })}</span>
            <ul className="reasonlist">
              {pick.reason_chips.slice(0, 3).map((chip) => (
                <li key={chip.code}>{reasonText(chip, locale)}</li>
              ))}
            </ul>
          </div>
        ) : null}
        <div className="featured__actions">
          <ActionButton
            key={`${deal.id}:${pick.handle}`}
            done={Boolean(done)}
            disabled={pick.invite_capped}
            pendingLabel={t('sh.inviting')}
            successLabel={t('sh.invited')}
            onAction={() => invite(deal.id, pick.handle, true)}
            testId="featured-invite"
          >
            {t('sh.inviteTo', { deal: title })}
          </ActionButton>
          <Link href={`/creators/profile?handle=${encodeURIComponent(pick.handle)}`} className="btn">
            {t('sh.viewProfile')}
          </Link>
          <button type="button" className="btn btn--ghost" disabled={saved[pick.handle]} onClick={() => void save(pick.handle)}>
            {saved[pick.handle] ? t('hire.ex.saved') : t('hire.ex.save')}
          </button>
        </div>
        {!featureOpen(me, 'direct_hire') ? <p className="card__hint">{t('sh.paidSoon')}</p> : null}
      </div>
    </section>
  );
}

/** "Creators matched to your deals": a tab per live deal, 4 compact cards each. */
export function MatchedCreators({ listings }: { listings: ListingView[] }) {
  const { t, locale } = useSession();
  const live = listings.filter((item) => item.status === 'ACTIVE').slice(0, 4);
  const [tab, setTab] = useState(0);
  const deal = live[Math.min(tab, Math.max(live.length - 1, 0))] ?? null;
  const picks = useApi<{ items: Pick[] }>(deal ? '/discovery/creators/recommended' : null, { listing_id: deal?.id });
  const { invited, error, invite } = useInvite();
  const { saved, save } = useSave();
  if (!deal) return null;
  return (
    <section className="card card__body homeblock" data-testid="home-matched">
      <h2 className="card__title">{t('sh.matchedTitle')}</h2>
      {live.length > 1 ? (
        <div className="tabbar" role="tablist">
          {live.map((item, i) => (
            <button key={item.id} type="button" role="tab" className="tabbar__tab" aria-selected={item.id === deal.id} onClick={() => setTab(i)}>
              {(locale === 'bn' && item.title_bn) || item.title_en}
            </button>
          ))}
        </div>
      ) : null}
      {error ? <ErrorState error={error} /> : null}
      {picks.data && !picks.data.items.length ? <p className="card__hint">{t('sh.noMatches')}</p> : null}
      <div className="matchgrid">
        {(picks.data?.items ?? []).slice(0, 4).map((pick) => {
          const done = invited[`${deal.id}:${pick.handle}`];
          return (
            <div key={pick.handle} className="matchcard">
              <strong>{pick.name}</strong>
              <span className="table__sub">@{pick.handle}</span>
              <div className="chiprow">
                {pick.reason_chips.slice(0, 2).map((chip) => (
                  <span key={chip.code} className="statuschip">
                    {reasonText(chip, locale)}
                  </span>
                ))}
              </div>
              <div className="chiprow">
                <button type="button" className="btn btn--sm btn--primary" disabled={done || pick.invite_capped} onClick={() => void invite(deal.id, pick.handle)}>
                  {done ? t('sh.invited') : t('sh.invite')}
                </button>
                <button type="button" className="btn btn--sm btn--ghost" disabled={saved[pick.handle]} onClick={() => void save(pick.handle)}>
                  {saved[pick.handle] ? t('hire.ex.saved') : t('hire.ex.save')}
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

/** "Your creator team" (top 4 by commission, the period) and "Bring the creators you know". */
export function CreatorTeam({ overview, failed = false }: { overview: SellerOverview | undefined; failed?: boolean }) {
  const { t, locale } = useSession();
  const loc = locale as NetLocale;
  return (
    <div className="stack">
      <section className="card card__body homeblock" data-testid="home-team">
        <div className="homeblock__head">
          <h2 className="card__title">{t('sh.teamTitle')}</h2>
          {overview && overview.team_size > 4 ? (
            <Link href="/creators/contracts" className="btn btn--sm btn--ghost">
              {t('sh.teamAll', { n: count(overview.team_size, loc) })}
            </Link>
          ) : null}
        </div>
        {/* S3: "no creators yet" only once the overview has answered. */}
        {!overview && !failed ? (
          <LoadingBlock rows={3} columns={3} />
        ) : overview && overview.team.length ? (
          <ol className="teamlist">
            {overview.team.map((member, i) => (
              <li key={member.creator_tenant_id}>
                <span className="teamlist__rank">{count(i + 1, loc)}</span>
                <span className="teamlist__who">
                  <strong>{member.name || `@${member.handle ?? ''}`}</strong>
                  <span className="table__sub">{t('sh.teamLine', { orders: count(member.orders, loc), delivered: count(member.delivered, loc) })}</span>
                </span>
                <span className="teamlist__earned">{formatPaisa(member.earned_paisa, { locale })}</span>
              </li>
            ))}
          </ol>
        ) : (
          <p className="card__hint">{t('sh.teamEmpty')}</p>
        )}
      </section>
      <InvitePanel />
    </div>
  );
}

/** "On your deals right now": the newest 5 market notifications (no new event store). */
export function DealActivity() {
  const { t, locale } = useSession();
  const list = useApi<Page<AppNotification>>('/notifications', { limit: 8, category: 'MARKET', lang: locale });
  const items = activityItems(list.data?.items);
  return (
    <section className="card card__body homeblock" data-testid="home-activity">
      <h2 className="card__title">{t('sh.activityTitle')}</h2>
      {!list.data && !list.error ? <LoadingBlock rows={3} columns={2} /> : null}
      {list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : null}
      {list.data && !items.length ? <p className="card__hint">{t('sh.activityEmpty')}</p> : null}
      <ul className="linklist">
        {items.map((item) => {
          const href = hrefFor(item, 'network');
          return (
            <li key={item.id} className="homestep homestep--row">
              <span className="homestep__text">
                <strong>{item.title}</strong>
                <span className="table__sub">{item.body}</span>
              </span>
              {href ? (
                <Link href={href} className="btn btn--sm btn--ghost">
                  {t('acct.open')}
                </Link>
              ) : null}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** "Shop profile N%" with the missing items, and paid hires while they are early access. */
export function ProfileAndEarly() {
  const { t } = useSession();
  const { me } = useShop();
  const settings = useApi<MarketSettings>('/market/settings', undefined, SHOWN);
  const meter = profileCompleteness(settings.data);
  const early = !featureOpen(me, 'campaigns') || !featureOpen(me, 'direct_hire');
  return (
    <section className="card card__body homeblock" data-testid="home-profile">
      <div className="homeblock__head">
        <h2 className="card__title">{settings.data ? t('sp.meter', { n: String(meter.percent) }) : t('nav.shopProfile')}</h2>
        <Link href="/creators/shop-profile" className="btn btn--sm">
          {t('acct.open')}
        </Link>
      </div>
      {settings.error ? <ErrorState error={settings.error} onRetry={settings.reload} /> : null}
      {/* S3: no 0 % meter before the shop profile has answered. */}
      {!settings.data && !settings.error ? <LoadingBlock rows={2} columns={1} /> : null}
      {settings.data ? (
        <div className="meter" role="progressbar" aria-label={t('nav.shopProfile')} aria-valuenow={meter.percent} aria-valuemin={0} aria-valuemax={100}>
          <span className="meter__fill" style={{ width: `${meter.percent}%` }} />
        </div>
      ) : null}
      {settings.data && meter.missing.length ? (
        <p className="card__hint">
          {t('sp.missing')} {meter.missing.map((item) => t(`sp.${item}` as StringKey)).join(' · ')}
        </p>
      ) : null}
      {early ? (
        <div className="gatebox">
          <strong>{t('sh.paidTitle')}</strong>
          <span className="card__hint">{t('ea.promise')}</span>
          <div>
            <Link href="/creators/campaigns" className="btn btn--sm">
              {t('ea.ask')}
            </Link>
          </div>
        </div>
      ) : null}
    </section>
  );
}
