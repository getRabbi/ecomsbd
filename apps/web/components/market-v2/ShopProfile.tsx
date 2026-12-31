'use client';

import '@/lib/market-v2-register';
import './market-v2.css';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useState, type ReactNode } from 'react';

import { ErrorState } from '@/components/ui';
import { WhenNear } from '@/components/WhenNear';
import { api } from '@/lib/api';
import { inDigits } from '@/lib/digits';
import { pct } from '@/lib/fees';
import type { StringKey } from '@/lib/i18n';
import { ratingText } from '@/lib/market-trust';
import { bestDeal, type ShopDeal, type ShopPage } from '@/lib/market-v2';
import { formatPaisa } from '@/lib/money';
import { creatorActs, meGate, verifyHref } from '@/lib/personas';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { parseSiteConfig } from '@/lib/site-config';
import { useApi } from '@/lib/useApi';

import { TakeButton, useDealTitle, useShopKind } from './DealCards';
import { Photo } from './Face';
import { CLOCK, Line, Star, TICK, VerifiedMark } from './icons';
import { ReviewBlock } from './ReviewBlock';
import { SectionNav } from './SectionNav';

/**
 * A shop as a creator sees it: who they are, what is open and what it pays, whether they
 * pay on time, whether parcels arrive, what creators say. A part without data is not drawn
 * (D1); sums and exact rates of other people are never shown (D2). `preview`: the shop's
 * own look at the same page, where nothing can be pressed.
 */
export function ShopProfile({
  shop,
  preview = false,
  card = false,
  paidWork = false,
  onChanged,
}: {
  shop: ShopPage;
  preview?: boolean;
  /** With `preview`: only the top of the page and its first products, on the shop's own page. */
  card?: boolean;
  /** Paid briefs are open to this creator. */
  paidWork?: boolean;
  onChanged?: () => void;
}) {
  const { t, locale } = useSession();
  const { me } = useShop();
  const router = useRouter();
  const titleOf = useDealTitle();
  const kindOf = useShopKind();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const money = (paisa: number) => formatPaisa(paisa, { locale });
  const deals = shop.deals ?? [];
  const briefs = shop.campaigns ?? [];
  const best = bestDeal(deals);
  const site = useApi<unknown>(best?.per_delivered_paisa ? '/public/site-config' : null);
  const payout = site.data ? (parseSiteConfig(site.data).pricing?.payout_fee_bps ?? 0) : 0;
  const strip = shop.payment_strip?.length ? shop.payment_strip : null;
  const onTime = strip?.filter(Boolean).length ?? 0;
  const about = locale === 'bn' ? (shop.about_bn ?? shop.about_en) : (shop.about_en ?? shop.about_bn);
  const kind = kindOf(shop.shop_category ?? shop.category);
  const rated = Boolean(shop.rating_avg && shop.reviews);
  const badges = shop.badges ?? (shop.pays_on_time ? ['PAYS_ON_TIME'] : []);
  const gate = meGate(me, creatorActs(me));

  async function run(work: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  const follow = () =>
    run(async () => {
      const path = `/network/brands/${shop.id}/follow`;
      await (shop.following ? api.delete(path) : api.post(path, {}));
      onChanged?.();
    });

  /** A chat is about a deal; without an open one, the chats already there. */
  const ask = () =>
    run(async () => {
      if (!best) return router.push('/studio/inbox');
      const thread = await api.post<{ id: string }>('/market/threads', { listing_id: best.id });
      return router.push(`/studio/inbox?thread=${thread.id}`);
    });

  /** Asking needs a verified Studio, as taking a deal does. */
  const askButton = (label: StringKey, className = '') =>
    preview || gate === 'pending' ? (
      <button type="button" className={`mv-btn ${className}`} disabled>
        {t(preview ? label : 'net.pending')}
      </button>
    ) : gate === 'open' ? (
      <button type="button" className={`mv-btn ${className}`} disabled={busy} onClick={() => void ask()} data-testid="brand-message">
        {t(label)}
      </button>
    ) : (
      <Link className={`mv-btn ${className}`} href={verifyHref('CREATOR')} title={t(label)}>
        {t('net.verify')}
      </Link>
    );

  const take = (deal: ShopDeal, look: { main?: boolean; className?: string } = {}) =>
    preview ? (
      <button type="button" className={`mv-btn${look.main === false ? '' : ' mv-btn--main'} ${look.className ?? ''}`} disabled>
        {t(!deal.deal_mode || deal.deal_mode === 'OPEN' ? 'mv.take' : 'deal.apply')}
      </button>
    ) : (
      <TakeButton deal={deal} {...look} />
    );

  const facts: [string, ReactNode][] = [];
  if (rated) facts.push([t('mv.sp.reviews', { n: shop.reviews ?? 0 }), <>{ratingText(shop.rating_avg ?? '', locale)} <Star key="star" size={20} /></>]);
  if (strip) facts.push([t('mv.sp.onTime'), t('mv.sp.of', { n: onTime, total: strip.length })]);
  if (shop.delivered_band) facts.push([t('mv.sp.band'), inDigits(shop.delivered_band, locale)]);

  const sections: [id: string, label: StringKey, drawn: boolean][] = [
    ['deals', 'mv.sp.nav.deals', true],
    ['pay', 'mv.sp.nav.pay', Boolean(strip)],
    ['delivery', 'mv.sp.nav.delivery', Boolean(shop.delivered_band)],
    ['reviews', 'mv.p.reviews', true],
    ['about', 'mv.p.about', Boolean(kind || shop.city || shop.facebook_page || shop.website)],
  ];
  const drawn = new Set(sections.filter(([, , on]) => on).map(([id]) => id));

  const Name = card ? 'h2' : 'h1';
  const top = (
      <section className="mv-shop">
        <div className="mv-shop__cover">{shop.cover_url ? <Photo name={shop.name} url={shop.cover_url} eager /> : null}</div>
        <div className="mv-shop__body">
          <div className="mv-shop__top">
            <span className="mv-shop__logo">
              <Photo name={shop.name} url={shop.logo_url ?? null} niche={shop.shop_category} eager />
            </span>
            {card ? null : (
            <span className="mv-row mv-shop__actions">
              <button
                type="button"
                className="mv-btn"
                disabled={preview || busy}
                aria-pressed={shop.following}
                onClick={() => void follow()}
                data-testid="brand-follow"
              >
                {t(shop.following ? 'mv.following' : 'mv.follow')}
              </button>
              {askButton('mv.message')}
            </span>
            )}
          </div>
          <div>
            <Name>
              {shop.name}
              {/* Creators only ever see verified shops; the shop itself sees where it stands. */}
              {!preview || me?.network_status === 'APPROVED' ? <VerifiedMark label={t('mv.verified')} size={26} /> : null}
            </Name>
            <p className="mv-soft">
              {[[kind, shop.city].filter(Boolean).join(', '), shop.since ? t('mv.sp.since', { month: longMonth(shop.since, locale) }) : null].filter(Boolean).join(' · ')}
            </p>
          </div>
          {about ? (
            <p className="mv-hero__bio breakall" data-testid="brand-about">
              {about}
            </p>
          ) : null}
          {badges.length ? (
            <div className="mv-tags">
              {badges.map((code) => (
                <span key={code} className="mv-tag mv-tag--good">
                  <Line d={TICK} size={15} width={3} />
                  {t((code === 'PAYS_ON_TIME' ? 'mv.paysOnTime' : code === 'FAST_REPLY' ? 'mv.repliesFast' : `trust.badge.${code}`) as StringKey)}
                </span>
              ))}
            </div>
          ) : null}
          {facts.length ? (
            <div className="mv-facts">
              {facts.map(([label, value]) => (
                <span key={label}>
                  <b>{value}</b>
                  <span>{label}</span>
                </span>
              ))}
            </div>
          ) : null}
          {error ? <ErrorState error={error} /> : null}
        </div>
      </section>
  );
  const row = (deal: ShopDeal, end?: ReactNode) => (
                <article key={deal.id} className="mv-offer" data-testid="brand-deal">
                  <span className="mv-thumb">
                    <Photo name={titleOf(deal)} url={deal.image_url ?? null} niche={deal.category} />
                  </span>
                  <span className="mv-grow">
                    <b>{titleOf(deal)}</b>
                    <span className="mv-soft">{t('mv.sp.share')}</span>
                  </span>
                  {deal.per_delivered_paisa ? (
                    <span className="mv-listing__pay">
                      <b>{money(deal.per_delivered_paisa)}</b>
                      <span>{t('mv.h.perDelivery')}</span>
                    </span>
                  ) : null}
                  {end}
                </article>
  );
  if (card) {
    return (
      <div className="mv-page sl-public" data-testid="shop-card">
        {top}
        {deals.length ? <div className="mv-rows sl-public__rows">{deals.slice(0, 3).map((deal) => row(deal))}</div> : null}
      </div>
    );
  }

  return (
    <div className="mv-page" data-bar={best ? true : undefined} data-testid="brand-profile">
      {top}

      <div className={best ? 'mv-profile' : 'mv-profile mv-profile--one'}>
        <div className="mv-profile__main">
          <SectionNav sections={sections.filter(([id]) => drawn.has(id)).map(([id, label]) => [id, t(label)])} label={t('mv.p.onPage')} />

          <section id="deals" className="mv-panel">
            <div className="mv-head">
              <h2>{t('mv.sp.deals')}</h2>
              {deals.length + briefs.length ? <span className="mv-soft">{t('mv.sp.open', { n: deals.length + briefs.length })}</span> : null}
            </div>
            {deals.length + briefs.length ? null : <p className="mv-soft">{t('mv.sp.none')}</p>}
            <div className="mv-rows">
              {deals.map((deal) => row(deal, take(deal, { main: false })))}
              {briefs.map((brief) => (
                <article key={brief.id} className="mv-offer">
                  <span className="mv-thumb">
                    <Photo name={brief.title} url={null} niche={brief.category} />
                  </span>
                  <span className="mv-grow">
                    <b>{brief.title}</b>
                    <span className="mv-soft">{t('mv.sp.brief')}</span>
                  </span>
                  {preview || !paidWork ? null : (
                    <Link className="mv-btn" href={`/studio/opportunities/${brief.id}`}>
                      {t('mv.w.invite.cta')}
                    </Link>
                  )}
                </article>
              ))}
            </div>
          </section>

          {strip ? (
            <section id="pay" className="mv-panel" data-testid="brand-strip">
              <div className="mv-head">
                <h2>{t('mv.sp.pay')}</h2>
                <span className="mv-soft">{t('mv.sp.last', { n: strip.length })}</span>
              </div>
              <div className="mv-weeks" role="img" aria-label={t('mv.sp.payLine', { n: onTime, total: strip.length })}>
                {strip.map((ok, i) => (
                  <span key={i} data-late={ok ? undefined : true}>
                    <Line d={ok ? TICK : CLOCK} size={18} width={ok ? 3 : 2.2} />
                  </span>
                ))}
              </div>
              <div className="mv-legend">
                <span>
                  <i /> {t('mv.sp.paid')}
                </span>
                {onTime < strip.length ? (
                  <span>
                    <i data-late="true" /> {t('mv.sp.late')}
                  </span>
                ) : null}
              </div>
              <p className="mv-soft">{t('mv.sp.payLine', { n: onTime, total: strip.length })}</p>
            </section>
          ) : null}

          {shop.delivered_band ? (
            <section id="delivery" className="mv-panel" data-testid="brand-delivery">
              <h2>{t('mv.sp.delivery')}</h2>
              <p className="mv-delivery">
                <b>{inDigits(shop.delivered_band, locale)}</b> {t('mv.sp.band')}
              </p>
              <p className="mv-note">{t('mv.sp.bandNote')}</p>
            </section>
          ) : null}

          {preview ? (
            <section id="reviews" className="mv-panel">
              <h2>{t('mv.sp.reviewsTitle')}</h2>
              {rated ? (
                <p className="mv-delivery">
                  <b>{ratingText(shop.rating_avg ?? '', locale)}</b> {t('mv.sp.reviews', { n: shop.reviews ?? 0 })}
                </p>
              ) : (
                <p className="mv-soft">{t('mv.sp.noReviews')}</p>
              )}
              {rated ? (
                <Link href="/creators/shop-profile?show=reviews" className="mv-more">
                  {t('mv.sp.previewReviews')}
                </Link>
              ) : null}
            </section>
          ) : (
            <WhenNear fallback={<div id="reviews" className="mv-panel mv-wait" />}>
              <ReviewBlock key={shop.id} path={`/network/brands/${encodeURIComponent(shop.id)}/reviews`} title={t('mv.sp.reviewsTitle')} none="mv.sp.noReviews" />
            </WhenNear>
          )}

          {drawn.has('about') ? (
            <section id="about" className="mv-panel">
              <h2>{t('mv.sp.about')}</h2>
              <dl className="mv-about">
                {kind ? (
                  <div>
                    <dt>{t('mv.sp.sells')}</dt>
                    <dd>{kind}</dd>
                  </div>
                ) : null}
                {shop.city ? (
                  <div>
                    <dt>{t('mv.sp.city')}</dt>
                    <dd>{shop.city}</dd>
                  </div>
                ) : null}
              </dl>
              {shop.facebook_page || shop.website ? (
                <div className="mv-tags">
                  {shop.facebook_page ? (
                    <a className="mv-btn" href={shop.facebook_page} target="_blank" rel="noopener noreferrer">
                      {t('mv.sp.facebook')}
                    </a>
                  ) : null}
                  {shop.website ? (
                    <a className="mv-btn" href={shop.website} target="_blank" rel="noopener noreferrer">
                      {t('mv.sp.website')}
                    </a>
                  ) : null}
                </div>
              ) : null}
            </section>
          ) : null}
        </div>

        {best ? (
          <aside className="mv-profile__side">
            <div className="mv-panel" data-testid="brand-best">
              <span className="mv-soft">{t('mv.sp.best')}</span>
              <h2>{titleOf(best)}</h2>
              {best.per_delivered_paisa ? (
                <>
                  <p className="mv-delivery">
                    {t('mv.youGet')} <b className="mv-goodword">{money(best.per_delivered_paisa)}</b> {t('mv.h.perDelivery')}
                  </p>
                  <p className="mv-note mv-note--good">{payout ? t('mv.sp.noFeePayout', { payout: pct(payout, locale) }) : t('mv.sp.noFee', { amount: money(best.per_delivered_paisa) })}</p>
                </>
              ) : null}
              {take(best, { className: 'mv-btn--big' })}
              {preview || gate === 'open' ? askButton('mv.sp.ask', 'mv-btn--big') : null}
            </div>
            {/* On a phone the price and the button stay in sight. */}
            <div className="mv-bar">
              <span className="mv-grow">
                <span className="mv-bar__name">{titleOf(best)}</span>
                {best.per_delivered_paisa ? (
                  <b className="mv-goodword">
                    {money(best.per_delivered_paisa)} <small>{t('mv.h.perDelivery')}</small>
                  </b>
                ) : null}
              </span>
              {take(best)}
            </div>
          </aside>
        ) : null}
      </div>
    </div>
  );
}

/** "September 2026" · "সেপ্টেম্বর ২০২৬" from "2026-09". */
function longMonth(month: string, locale: string): string {
  return new Date(`${month}-15T00:00:00Z`)
    .toLocaleDateString(locale === 'bn' ? 'bn-BD' : 'en-GB', { month: 'long', year: 'numeric', timeZone: 'UTC' })
    .replace(',', '');
}
