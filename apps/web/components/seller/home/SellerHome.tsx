'use client';

import '@/lib/market-v2-register';
import '@/lib/seller-register';
import '@/components/market-v2/market-v2.css';
import '@/components/studio/studio.css';
import '../seller.css';
import dynamic from 'next/dynamic';
import Link from 'next/link';
import { useState } from 'react';

import type { IconName } from '@/components/icons';
import { useCreatorActions, InviteButton, type CreatorActions } from '@/components/market-v2/actions';
import { creatorHref } from '@/components/market-v2/CreatorCardV2';
import { AccessStatus } from '@/components/network/Access';
import { CreatorCard, NeedRow } from '@/components/seller/parts';
import { ShopSetupLine } from '@/components/seller/ShopSetupLine';
import { PageHeader } from '@/components/shell';
import { Holding, Nothing, Panel, Thumb, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { WhenNear } from '@/components/WhenNear';
import type { AnalyticsReport } from '@/lib/analytics';
import { percent } from '@/lib/channel';
import { featureOpen, featureState, gateOfState, mayEditShopProfile } from '@/lib/features';
import { earnFromTerms } from '@/lib/listings';
import type { ListingView } from '@/lib/market';
import { ratingText } from '@/lib/market-trust';
import { fromExplore, platformLabel, shortCount, type CreatorModel } from '@/lib/market-v2';
import { shownShop } from '@/lib/me';
import type { NetLocale } from '@/lib/network';
import { useMediaQuery } from '@/lib/prefs';
import { needHref, needWords, NEEDS_SHOWN, running, SELLING_GO, sellingNow, sparkPath, type NeedKind, type SellerHomeAnswer, type SellerNeed, type SellingState } from '@/lib/seller-home';
import { greetingKey } from '@/lib/seller-overview';
import { nextStep, stepHref, type ShopSetup } from '@/lib/shop-setup';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

import { soldWhat } from './soldWhat';

/** Only a shop that has not started yet sees it. */
const NewShop = dynamic(() => import('./NewShop').then((m) => m.NewShop), { ssr: false, loading: () => <Holding height={560} /> });

const PHONE = '(max-width: 767px)';

/** Seller Home (seller final, S3): the first screen from one read, the rest when it comes near. */
export function SellerHome() {
  const { t } = useSums();
  const { me, can, current } = useShop();
  // A shop builds its page before it is verified, when `/me` still hides `market.view`.
  const asks = can('market.view') || mayEditShopProfile(me, can);
  const home = useApi<SellerHomeAnswer>(asks ? '/market/seller-home' : null);
  // What Home showed last, kept by the API for a short time: on screen until the new answer is here.
  const last = useApi<SellerHomeAnswer | null>(asks && !home.data ? '/market/seller-home/last' : null);
  const actions = useCreatorActions();
  const gate = gateOfState(featureState(me, 'deals'));
  const data = home.data ?? (home.error ? null : last.data);
  if (data?.start.new_shop) return <NewShop home={data} onChanged={home.reload} />;

  const postFirst = data !== null && data !== undefined && sellingNow(data) === 'post';
  const name = data?.shop_name ?? shownShop(me)?.name ?? '';
  return (
    <>
      <div className="sl-head">
        <PageHeader
          title={name ? t(greetingKey(new Date()), { shop: name }) : t('nav.home')}
          short={t('nav.home')}
          actions={
            <>
              <Link href="/creators/deals/new" className={`btn${postFirst ? ' btn--primary' : ''}`}>
                {t('s.home.post')}
              </Link>
              <Link href="/creators/explore" className={`btn${postFirst ? '' : ' btn--primary'}`}>
                {t('s.home.find')}
              </Link>
            </>
          }
        />
      </div>
      <div className="content sf-page sl-home" data-testid="seller-home">
        {data && current ? <ShopSetupLine setup={data.setup} tenantId={current.id} /> : null}
        {gate === 'closed' ? <AccessStatus gate={gate} /> : null}
        {home.error && !data ? <ErrorState error={home.error} onRetry={home.reload} /> : null}
        {asks && !data && !home.error ? (
          <>
            <div className="sl-two">
              <Holding height={350} label={t('s.home.needs')} />
              <Holding height={350} />
            </div>
            <Holding height={230} />
          </>
        ) : null}
        {data ? (
          <>
            <div className="sl-two">
              <Needs needs={data.needs} setup={data.setup} selling={sellingNow(data)} />
              <Sales totals={data.totals} />
            </div>
            <Creators home={data} actions={actions} />
            <Link href="/creators/deals/new" className="sf-btn sf-btn--big sf-narrow">
              {t('s.home.postWide')}
            </Link>
          </>
        ) : null}
        <Lower products={Boolean(data)} />
        {actions.dialog}
      </div>
    </>
  );
}

const ICONS: Record<NeedKind, IconName> = {
  DRAFT: 'document',
  POST: 'document',
  PROBLEM: 'wallet',
  PAY: 'wallet',
  PAY_JOB: 'wallet',
  PAY_JOBS: 'wallet',
  BILL: 'wallet',
  CHECK: 'orders',
  CALL: 'orders',
  SEND: 'couriers',
  REQUEST: 'user',
  SAMPLE: 'products',
  BID: 'briefcase',
  MESSAGE: 'messaging',
  REVIEW: 'star',
};

/** "Needs you today" (D5): one list, the first thing has the strong button. */
function Needs({ needs, setup, selling }: { needs: SellerNeed[]; setup: ShopSetup; selling: SellingState }) {
  const { t, locale, money, dayMonth, fullDay, when } = useSums();
  const [all, setAll] = useState(false);
  const say = { t: t as never, locale, money, day: dayMonth, weekday: fullDay, time: when, short: (n: number) => shortCount(n, locale) };
  const more = needs.length > NEEDS_SHOWN;
  // "Nothing waits for you" is true only when the shop page is done too.
  const sell = selling === 'live' ? null : SELLING_GO[selling];
  const step = needs.length || sell ? null : nextStep(setup);
  return (
    <Panel
      title={t('s.home.needs')}
      testId="home-needs"
      aside={
        more ? (
          <button type="button" className="sf-link" onClick={() => setAll(!all)} aria-expanded={all}>
            {all ? t('s.home.less') : t('s.home.allN', { n: needs.length })}
          </button>
        ) : undefined
      }
    >
      {needs.length || sell ? (
        <ul className="sl-needs">
          {(all ? needs : needs.slice(0, NEEDS_SHOWN)).map((need, i) => {
            const words = needWords(need, say);
            return (
              <NeedRow
                key={`${need.kind}-${need.id ?? ''}-${i}`}
                testId={`need-${need.kind}`}
                picture={need.avatar_url}
                icon={need.avatar_url ? undefined : ICONS[need.kind]}
                name={need.name ?? ''}
                title={words.title}
                detail={words.detail}
                late={words.late}
                href={needHref(need)}
                action={words.action}
                main={i === 0}
              />
            );
          })}
          {sell ? (
            // Never behind "See all": without a live product no creator can be invited.
            <NeedRow testId="need-selling" icon="products" name="" title={t('s.ready.none')} detail={t(`s.ready.${selling}` as 's.ready.post')} href={sell.href} action={t(sell.label as 's.home.post')} main={!needs.length} />
          ) : null}
        </ul>
      ) : step ? (
        <ul className="sl-needs">
          <NeedRow testId="need-setup" icon="store" name="" title={t(`s.set.go.${step.key}`)} detail={t(`s.set.line.${step.key}`)} href={stepHref(step.key)} action={t('s.shop.add')} main />
        </ul>
      ) : (
        <Nothing title={t('s.home.nothing')} hint={t('s.home.nothingHint')} />
      )}
    </Panel>
  );
}

/** The navy card: what creators sold in 30 days and what it cost. */
function Sales({ totals }: { totals: SellerHomeAnswer['totals'] }) {
  const { t, locale, money, count } = useSums();
  if (!totals) {
    return (
      <section className="sl-sales" data-testid="home-sales">
        <p className="sl-sales__soft">{t('s.home.sales')}</p>
        <strong className="sl-sales__none">{t('s.home.noSales')}</strong>
        <p>{t('s.home.noSalesHint')}</p>
      </section>
    );
  }
  const values = running(totals.series);
  const line = sparkPath(values, 300, 84);
  return (
    <section className="sl-sales" data-testid="home-sales">
      <p className="sl-sales__soft">{t('s.home.sales')}</p>
      <strong className="sl-sales__sum">{money(totals.sales_paisa)}</strong>
      {totals.back_per_taka_x100 !== null ? <p className="sf-wide">{t('s.home.back', { sum: money(totals.back_per_taka_x100) })}</p> : null}
      <p className="sf-narrow">{t('s.home.deliveredLine', { n: totals.delivered, sum: money(totals.commission_paisa) })}</p>
      {values.length > 1 ? (
        <svg className="sf-wide" viewBox="0 0 300 84" preserveAspectRatio="none" role="img" aria-label={t('s.home.spark', { sum: money(totals.sales_paisa) })}>
          <path d={`${line} L297 84 L3 84 Z`} fill="#ff8a5c" opacity="0.18" />
          <path d={line} fill="none" stroke="#ff8a5c" strokeWidth="3" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
        </svg>
      ) : null}
      <dl className="sf-wide">
        <div>
          <dt>{t('s.home.delivered')}</dt>
          <dd>{count(totals.delivered)}</dd>
        </div>
        {totals.delivery_rate_bps !== null ? (
          <div>
            <dt>{t('s.home.safely')}</dt>
            <dd>{percent(totals.delivery_rate_bps, locale as NetLocale)}</dd>
          </div>
        ) : null}
        <div>
          <dt>{t('s.home.commission')}</dt>
          <dd>{money(totals.commission_paisa)}</dd>
        </div>
      </dl>
      <Link href="/analytics">{t('s.home.what')}</Link>
    </section>
  );
}

/** Measured things only (D10); a creator without them is "New here". */
function useProof() {
  const { t, num, locale } = useSums();
  return (creator: CreatorModel): string => {
    if (creator.band) return t('s.home.band', { band: num(creator.band) });
    if (creator.rating && creator.reviews) return t('s.home.rating', { rating: ratingText(creator.rating, locale) });
    return t('s.home.newHere');
  };
}

function Creators({ home, actions }: { home: SellerHomeAnswer; actions: CreatorActions }) {
  const { t, locale, money } = useSums();
  const { me } = useShop();
  const proof = useProof();
  const what = soldWhat(home, locale);
  // D9: no price of a paid video while the shop cannot order one.
  const hiring = featureOpen(me, 'direct_hire');
  if (!home.creators.length) return null;
  return (
    <section className="sf-block sl-for" data-testid="home-creators">
      <div className="sf-head">
        <h2 className="sl-h2">
          {t('s.home.creators')} {what ? <small className="sf-wide">{t('s.home.sell', { what })}</small> : null}
        </h2>
        <Link href="/creators/explore">{t('s.home.all')}</Link>
      </div>
      <div className="sl-cards">
        {home.creators.map((card) => {
          const creator = fromExplore(card);
          const problem = actions.problem(creator.handle);
          const facts = [
            creator.views ? { label: t('s.home.views'), value: shortCount(creator.views, locale) } : null,
            creator.onTimeBps !== null ? { label: t('s.home.onTime'), value: percent(creator.onTimeBps, locale as NetLocale) } : null,
            hiring && creator.prices.SHORT_VIDEO ? { label: t('s.home.reel'), value: money(creator.prices.SHORT_VIDEO) } : null,
          ].filter((fact) => fact !== null);
          return (
            <CreatorCard
              key={creator.handle}
              side
              name={creator.name}
              href={creatorHref(creator.handle)}
              photo={creator.photo}
              niche={creator.niches[0]}
              on={
                creator.followers
                  ? t('s.home.on', { platform: platformLabel(creator.platform), n: shortCount(creator.followers, locale) })
                  : platformLabel(creator.platform)
              }
              why={proof(creator)}
              facts={facts}
            >
              {problem ? <ErrorState error={problem} /> : null}
              <Link className="sf-btn" href={creatorHref(creator.handle)}>
                <span className="sf-wide">{t('s.home.profile')}</span>
                <span className="sf-narrow">{t('s.home.see')}</span>
              </Link>
              <InviteButton subject={{ creator, invited: card.invited }} actions={actions} className="sl-invite" testId="home-invite" />
            </CreatorCard>
          );
        })}
      </div>
    </section>
  );
}

/** Under the first screen, for a wide screen only: a phone has them on Work and in the shop's menu. */
function Lower({ products }: { products: boolean }) {
  const { me, can } = useShop();
  const phone = useMediaQuery(PHONE);
  if (phone) return null;
  return (
    <>
      {products && can('market.view') && featureOpen(me, 'deals') ? (
        <WhenNear fallback={<Holding height={260} />}>
          <Products />
        </WhenNear>
      ) : null}
      {/* `/analytics/today` needs the money permission; a shop that never used the Workstation has no row of zeros. */}
      {me?.workstation_used === true && can('money.view') ? (
        <WhenNear fallback={<Holding height={60} />}>
          <OrdersToday />
        </WhenNear>
      ) : null}
    </>
  );
}

const ROWS = 3;

/** The three products that sold most in 30 days; what each pays comes from its own terms. */
function Products() {
  const { t, locale, money, count } = useSums();
  const listings = useApi<{ items: ListingView[] }>('/market/listings', { status: 'ACTIVE' });
  const report = useApi<AnalyticsReport>('/market/seller/analytics', { days: 30 });
  if (listings.error || (listings.data && !listings.data.items.length)) return null;
  if (!listings.data || (!report.data && !report.error)) return <Holding height={260} />;
  const sold = new Map((report.data?.listings ?? []).map((row) => [row.listing_id, row]));
  const rows = listings.data.items
    .map((item) => ({ item, row: sold.get(item.id) }))
    .sort((a, b) => (b.row?.sales_paisa ?? 0) - (a.row?.sales_paisa ?? 0))
    .slice(0, ROWS);
  return (
    <Panel title={t('s.home.products')} testId="home-products" className="sl-products" aside={<Link href="/creators/work?tab=products">{t('s.home.all')}</Link>}>
      <table className="sl-table">
        <thead>
          <tr>
            <th scope="col">{t('s.home.product')}</th>
            <th scope="col">{t('s.home.youPay')}</th>
            <th scope="col">{t('s.home.nCreators')}</th>
            <th scope="col">{t('s.home.delivered')}</th>
            <th scope="col">{t('s.home.sales30')}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ item, row }) => {
            const title = (locale === 'bn' && item.title_bn) || item.title_en;
            return (
              <tr key={item.id}>
                <th scope="row">
                  <Link href={`/creators/deals/${item.id}`}>
                    <Thumb url={item.image_urls[0] ?? null} name={title} size={42} />
                    <span>{title}</span>
                  </Link>
                </th>
                <td>{money(earnFromTerms(item.terms, item.display_price_paisa))}</td>
                <td>{count(row?.creators ?? 0)}</td>
                <td>{count(row?.delivered ?? 0)}</td>
                <td>
                  <b>{money(row?.sales_paisa ?? 0)}</b>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </Panel>
  );
}

interface WorkstationDay {
  orders_today: number;
  delivered_today: number;
  cod_outstanding_paisa: number;
}

/** D2 (network-first): the only Workstation part on Home. */
function OrdersToday() {
  const { t, money, count } = useSums();
  const day = useApi<WorkstationDay>('/analytics/today').data;
  if (!day) return null;
  return (
    <section className="sf-card sl-today" data-testid="ws-strip">
      <h2>{t('s.home.today')}</h2>
      <p>
        <b>{count(day.orders_today)}</b> {t('s.home.new')}
      </p>
      <p>
        <b>{count(day.delivered_today)}</b> {t('s.home.delivered').toLowerCase()}
      </p>
      <p>
        <b>{money(day.cod_outstanding_paisa)}</b> {t('s.home.cod')}
      </p>
      <Link href="/dashboard" data-testid="ws-strip-open">
        {t('s.home.workstation')}
      </Link>
    </section>
  );
}
