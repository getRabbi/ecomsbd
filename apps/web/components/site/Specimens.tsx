import { money, number, perDelivered, title, type DealCard } from '@/lib/network';
import type { PublicCreator } from '@/lib/site-api';
import type { VerifiedPlatform } from '@/lib/site-config';
import { fillCopy, PLATFORM_NAMES, siteCopy, sitePath, type SiteLocale } from '@/lib/site-copy';

import { Glyph } from './glyphs';
import s from './site.module.css';

/**
 * WP-S1: the product, shown as the product. These are the workspace's own
 * screens and cards (same fields, same app type sizes) rendered on the server
 * with sample data, and every one is labelled as a preview. Live strips use the
 * same cards with the public API's data.
 */

export const SAMPLE = {
  pricePaisa: 185_000,
  perDeliveredPaisa: 18_000,
  handle: '@mitu.styles',
  code: 'MITU180',
  orderId: 1052,
  slotPaisa: 200_000,
  bids: [
    { handle: '@mitu.styles', platform: 'youtube', views: 12_400, paisa: 600_000 },
    { handle: '@rafi.reviews', platform: 'facebook', views: 8_900, paisa: 450_000 },
    { handle: '@nabila.daily', platform: 'instagram', views: 15_100, paisa: 750_000 },
  ],
  kpis: { today: 37, toShip: 12, codDuePaisa: 4_825_000, profitPaisa: 9_870_000 },
  orders: [
    { id: 1052, paisa: 185_000, courier: 'Steadfast' },
    { id: 1051, paisa: 240_000, courier: 'Pathao' },
    { id: 1050, paisa: 125_000, courier: 'Pathao' },
    { id: 1049, paisa: 310_000, courier: 'Steadfast' },
  ],
} as const;

function n(value: number, locale: SiteLocale): string {
  return new Intl.NumberFormat(locale === 'bn' ? 'bn-BD' : 'en-BD').format(value);
}

function id(value: number, locale: SiteLocale): string {
  return `#${number(value, locale)}`;
}

export function PreviewChip({ locale, shop }: { locale: SiteLocale; shop?: boolean }) {
  const t = siteCopy[locale].common;
  return <span className={`${s.chip} ${s.chipPreview}`}>{shop ? t.previewShop : t.preview}</span>;
}

/** Hero: one order's path, deal → share → order → delivered → commission. */
export function FlowPreview({ locale }: { locale: SiteLocale }) {
  const t = siteCopy[locale].hero.flow;
  const steps = [
    <div className={s.mini} key="deal">
      <span className={s.swatch} aria-hidden="true" />
      <span className={s.miniCol}>
        <strong>{t.product}</strong>
        <span className={s.miniMuted}>
          {t.shop} · <span className={s.num}>{money(SAMPLE.pricePaisa, locale)}</span>
        </span>
      </span>
      <span className={`${s.miniEnd} ${s.tag}`}>
        {money(SAMPLE.perDeliveredPaisa, locale)} {t.perDelivered}
      </span>
    </div>,
    <div className={s.mini} key="share">
      <span className={s.avatar} aria-hidden="true">
        MS
      </span>
      <span className={s.miniCol}>
        <strong>
          {SAMPLE.handle} <span className={s.miniMuted}>{t.shared}</span>
        </strong>
        <span className={s.linkPill}>ecomsbd.com/go/{SAMPLE.code}</span>
      </span>
    </div>,
    <div className={s.mini} key="order">
      <span className={s.miniCol}>
        <strong>
          {t.order} {id(SAMPLE.orderId, locale)}
        </strong>
        <span className={s.miniMuted}>
          {t.district} · COD <span className={s.num}>{money(SAMPLE.pricePaisa, locale)}</span>
        </span>
      </span>
      <span className={`${s.miniEnd} ${s.tag}`}>
        {t.code} {SAMPLE.code}
      </span>
    </div>,
    <div className={s.mini} key="delivered">
      <Glyph name="truck" size={22} />
      <span className={s.miniCol}>
        <strong>Steadfast</strong>
        <span className={s.miniMuted}>{id(SAMPLE.orderId, locale)}</span>
      </span>
      <span className={`${s.miniEnd} ${s.tag} ${s.tagGood}`}>{t.delivered}</span>
    </div>,
    <div className={s.mini} key="commission">
      <span className={s.miniCol}>
        <span className={s.metric}>+{money(SAMPLE.perDeliveredPaisa, locale)}</span>
        <span className={s.miniMuted}>
          {t.commission} · {t.payable}
        </span>
      </span>
    </div>,
  ];
  return (
    <figure className={s.flow} aria-label={t.label} style={{ margin: 0 }}>
      <figcaption className={s.flowHead}>
        <span>{t.label}</span>
        <PreviewChip locale={locale} />
      </figcaption>
      <ol className={s.flowList}>
        {steps.map((content, index) => (
          <li className={s.flowStep} key={index}>
            <span className={s.flowNode} aria-hidden="true">
              {number(index + 1, locale)}
            </span>
            <div>
              <span className={s.flowStepLabel}>{t.steps[index]}</span>
              {content}
            </div>
          </li>
        ))}
      </ol>
    </figure>
  );
}

/** The commission deal card a creator sees in the feed. */
export function DealSpecimen({ locale }: { locale: SiteLocale }) {
  const t = siteCopy[locale];
  return (
    <div className={s.deal}>
      <span className={s.swatch} aria-hidden="true" />
      <div>
        <p className={s.dealTitle}>{t.hero.flow.product}</p>
        <span className={s.miniMuted}>
          {t.hero.flow.shop} · <span className={s.num}>{money(SAMPLE.pricePaisa, locale)}</span>
        </span>
        <div className={s.dealEarn}>
          {money(SAMPLE.perDeliveredPaisa, locale)} {t.hero.flow.perDelivered}
        </div>
      </div>
      <div className={s.dealBar}>
        <span className={s.miniMuted}>{t.trust.items.delivered.title}</span>
        <span className={s.miniButton}>{t.modes.items.commission.name}</span>
      </div>
    </div>
  );
}

/** The seller's bid table on a campaign: sealed from the other creators. */
export function BidTable({ locale, verified }: { locale: SiteLocale; verified: VerifiedPlatform[] }) {
  const t = siteCopy[locale].modes.bids;
  return (
    <div>
      <table className={s.table}>
        <thead>
          <tr>
            <th scope="col">{t.creator}</th>
            <th scope="col" className={s.hideSmall}>
              {t.platform}
            </th>
            <th scope="col" className={s.right}>
              {t.views}
            </th>
            <th scope="col" className={s.right}>
              {t.bid}
            </th>
          </tr>
        </thead>
        <tbody>
          {SAMPLE.bids.map((bid) => (
            <tr key={bid.handle}>
              <td>{bid.handle}</td>
              <td className={s.hideSmall}>{PLATFORM_NAMES[bid.platform]}</td>
              <td className={`${s.right} ${s.num}`}>
                {n(bid.views, locale)}
                {verified.includes(bid.platform as VerifiedPlatform) ? (
                  <Glyph name="check" size={14} className={s.verifiedTick} />
                ) : null}
              </td>
              <td className={`${s.right} ${s.num}`}>{money(bid.paisa, locale)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <span className={s.sealedNote}>
        <Glyph name="lock" size={14} />
        {t.sealed}
      </span>
    </div>
  );
}

/** A direct hire's progress, as both sides see it. */
export function HireTimeline({ locale }: { locale: SiteLocale }) {
  const steps = siteCopy[locale].modes.hire;
  return (
    <ol className={s.timeline}>
      {steps.map((step, index) => (
        <li key={step} data-state={index < 3 ? 'done' : index === 3 ? 'now' : 'next'}>
          {step}
        </li>
      ))}
    </ol>
  );
}

/** A swarm campaign: one price, many slots. */
export function SwarmSlots({ locale }: { locale: SiteLocale }) {
  const t = siteCopy[locale].modes.swarm;
  const initials = ['MS', 'RR', 'ND', 'TK', 'SA', 'FJ', 'AH'];
  return (
    <div>
      <div className={s.slots} aria-hidden="true">
        {Array.from({ length: 10 }, (_, index) => (
          <span key={index} className={s.slot} data-filled={index < initials.length}>
            {initials[index] ?? ''}
          </span>
        ))}
      </div>
      <div className={s.slotLine}>
        <strong>{fillCopy(t.filled, { n: number(10, locale), m: number(initials.length, locale) })}</strong>
        <span className={s.num}>
          {money(SAMPLE.slotPaisa, locale)} {t.perSlot}
        </span>
      </div>
    </div>
  );
}

/** The workspace dashboard with the Network | Business switcher on Business. */
export function DashboardPreview({ locale }: { locale: SiteLocale }) {
  const t = siteCopy[locale].business;
  const nav = siteCopy[locale].business.screen;
  return (
    <div className={s.browser} aria-hidden="true">
      <div className={s.browserBar}>
        <i />
        <i />
        <i />
        <span className={s.url}>app.ecomsbd.com/dashboard</span>
      </div>
      <div className={s.app}>
        <div className={s.appSide}>
          <span data-on="true">{t.dashboard.title}</span>
          <span>{nav.orders}</span>
          <span>{t.dashboard.items[1]}</span>
          <span>{t.dashboard.items[2]}</span>
          <span>{t.dashboard.items[3]}</span>
          <span>{t.dashboard.items[4]}</span>
        </div>
        <div className={s.appMain}>
          <div className={s.appTop}>
            <strong>{nav.today}</strong>
            <span className={s.switcher}>
              <span>{t.switcher.network}</span>
              <span data-on="true">{t.switcher.business}</span>
            </span>
          </div>
          <div className={s.kpis}>
            <div className={s.kpi}>
              <span>{nav.today}</span>
              <strong>{number(SAMPLE.kpis.today, locale)}</strong>
            </div>
            <div className={s.kpi}>
              <span>{nav.toShip}</span>
              <strong>{number(SAMPLE.kpis.toShip, locale)}</strong>
            </div>
            <div className={s.kpi}>
              <span>{nav.codDue}</span>
              <strong>{money(SAMPLE.kpis.codDuePaisa, locale)}</strong>
            </div>
            <div className={s.kpi}>
              <span>{nav.profit}</span>
              <strong style={{ color: 'var(--good)' }}>{money(SAMPLE.kpis.profitPaisa, locale)}</strong>
            </div>
          </div>
          <table className={s.table}>
            <thead>
              <tr>
                <th>{nav.order}</th>
                <th className={s.right}>{nav.amount}</th>
                <th className={s.hideSmall}>{nav.courier}</th>
                <th>{nav.status}</th>
              </tr>
            </thead>
            <tbody>
              {SAMPLE.orders.map((order, index) => (
                <tr key={order.id}>
                  <td className={s.num}>{id(order.id, locale)}</td>
                  <td className={`${s.right} ${s.num}`}>{money(order.paisa, locale)}</td>
                  <td className={s.hideSmall}>{order.courier}</td>
                  <td>
                    <span className={`${s.tag} ${index >= 2 ? s.tagGood : ''}`}>{nav.statuses[index]}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className={s.reconcile}>
            <strong>{nav.reconcile}</strong>
            <span className={`${s.tag} ${s.tagGood}`}>{nav.matched}</span>
            <span className={s.tag}>{nav.mismatch}</span>
          </div>
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------- live strip cards ---

export function LiveDealCard({ deal, locale }: { deal: DealCard; locale: SiteLocale }) {
  return (
    <a className={s.card} href={sitePath(`/deals/${encodeURIComponent(deal.slug)}`, locale)}>
      {deal.image_urls[0] ? (
        // Presigned storage links; no image optimiser on this plan.
        // eslint-disable-next-line @next/next/no-img-element
        <img className={s.cardImage} src={deal.image_urls[0]} alt="" loading="lazy" width={400} height={300} />
      ) : (
        <span className={`${s.cardImage} ${s.cardImageEmpty}`} aria-hidden="true">
          <Glyph name="store" size={28} />
        </span>
      )}
      <span className={s.cardBody}>
        <strong>{title(deal, locale)}</strong>
        <span className={s.miniMuted}>
          {deal.seller_name} · <span className={s.num}>{money(deal.display_price_paisa, locale)}</span>
        </span>
        <span className={s.dealEarn}>{perDelivered(deal, locale)}</span>
      </span>
    </a>
  );
}

function initialsOf(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? '')
    .join('');
}

export function CreatorCard({
  creator,
  locale,
  niches,
}: {
  creator: PublicCreator;
  locale: SiteLocale;
  /** Niche slug to its name in this language, when the page has the list. */
  niches?: Record<string, string>;
}) {
  const t = siteCopy[locale].live;
  const top = [...creator.stats].sort((a, b) => (b.median_views ?? 0) - (a.median_views ?? 0))[0];
  return (
    <a className={`${s.card} ${s.creatorCard}`} href={`/@${encodeURIComponent(creator.handle)}`}>
      <span className={s.creatorTop}>
        {creator.avatar_urls[0] ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img className={s.avatarImg} src={creator.avatar_urls[0]} alt="" loading="lazy" width={48} height={48} />
        ) : (
          <span className={s.avatar} aria-hidden="true">
            {initialsOf(creator.display_name)}
          </span>
        )}
        <span className={s.miniCol}>
          <strong>{creator.display_name}</strong>
          <span className={s.miniMuted}>@{creator.handle}</span>
        </span>
      </span>
      <span className={s.miniMuted}>
        {[...creator.niches.slice(0, 2).map((slug) => niches?.[slug] ?? slug), fillCopy(t.level, { n: number(creator.level, locale) })].join(' · ')}
      </span>
      {top?.median_views ? (
        <span>
          {PLATFORM_NAMES[top.platform] ?? top.platform} · {t.views}{' '}
          <strong className={s.num}>{n(top.median_views, locale)}</strong>
          {top.verified ? <span className={s.verifiedMark}> · {t.verified}</span> : null}
        </span>
      ) : null}
      {creator.rate_from_paisa ? (
        <span className={s.dealEarn}>{fillCopy(t.from, { amount: money(creator.rate_from_paisa, locale) })}</span>
      ) : null}
    </a>
  );
}
