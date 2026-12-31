'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import Link from 'next/link';

import { ErrorState, LoadingBlock } from '@/components/ui';
import type { Page } from '@/lib/api';
import { count } from '@/lib/channel';
import { featureOpen } from '@/lib/features';
import type { StringKey } from '@/lib/i18n';
import type { MarketSettings } from '@/lib/market';
import { formatPaisa } from '@/lib/money';
import type { NetLocale } from '@/lib/network';
import type { AppNotification } from '@/lib/notifications';
import { activityItems, hrefFor } from '@/lib/notifications';
import type { SellerOverview } from '@/lib/seller-overview';
import { useSession } from '@/lib/session';
import { profileCompleteness } from '@/lib/shop-profile';
import { useShop } from '@/lib/shop';
import { SHOWN, useApi } from '@/lib/useApi';

/** P4 Seller Home blocks (SellerHome.dc.html), each from real data only (D13). */

/** The last seven days; longer periods are in Analytics. */
export function useOverview(enabled: boolean) {
  return useApi<SellerOverview>(enabled ? '/market/seller/overview' : null, { days: 7 });
}

/** "Your creator team": the top 4 by commission in the last seven days. */
export function CreatorTeam({ overview, failed = false }: { overview: SellerOverview | undefined; failed?: boolean }) {
  const { t, locale } = useSession();
  const loc = locale as NetLocale;
  return (
    <section className="card card__body homeblock" data-testid="home-team">
      <div className="homeblock__head">
        <h2 className="card__title">{t('sh.teamTitle')}</h2>
        {overview && overview.team_size > 4 ? (
          <Link href="/creators/work?tab=products&show=creators" className="btn btn--sm btn--ghost">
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
        <h2 className="card__title">{settings.data ? t('sp.meter', { n: meter.percent }) : t('nav.shopPage')}</h2>
        <Link href="/creators/shop-profile" className="btn btn--sm">
          {t('acct.open')}
        </Link>
      </div>
      {settings.error ? <ErrorState error={settings.error} onRetry={settings.reload} /> : null}
      {/* S3: no 0 % meter before the shop profile has answered. */}
      {!settings.data && !settings.error ? <LoadingBlock rows={2} columns={1} /> : null}
      {settings.data ? (
        <div className="meter" role="progressbar" aria-label={t('nav.shopPage')} aria-valuenow={meter.percent} aria-valuemin={0} aria-valuemax={100}>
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
            <Link href="/creators/work?tab=jobs&show=briefs" className="btn btn--sm">
              {t('ea.ask')}
            </Link>
          </div>
        </div>
      ) : null}
    </section>
  );
}
