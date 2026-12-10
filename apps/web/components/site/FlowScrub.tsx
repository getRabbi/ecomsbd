import Link from 'next/link';

import { money, number } from '@/lib/network';
import type { SiteConfig } from '@/lib/site-config';
import { siteCopy, sitePath, type SiteLocale } from '@/lib/site-copy';

import { Glyph } from './glyphs';
import { SectionHead } from './parts';
import s from './site.module.css';

/**
 * WP-S2: "One order, start to finish" — five step cards, Deal → Share →
 * Order → Delivered → Commission, with generic names. Where the browser has
 * scroll-driven animations (and motion is welcome) the section holds still
 * for ~150 vh while the steps light up one by one (CSS `view-timeline`);
 * otherwise it is a static row on a laptop and a list on a phone, every step
 * visible. `full` (/how-it-works) adds what happens at each step.
 */

const PRICE_PAISA = 185_000;
const COMMISSION_PAISA = 18_000;
const ORDER_NO = 1052;

export function FlowScrub({
  locale,
  config,
  full = false,
}: {
  locale: SiteLocale;
  config: SiteConfig;
  full?: boolean;
}) {
  const t = siteCopy[locale].flow;
  const how = siteCopy[locale].howPage;
  const orderNo = `#${number(ORDER_NO, locale)}`;
  const captions = [
    ...how.deal.map((step) => step.body),
    config.money.escrow_live ? how.dealPaid.escrow : how.dealPaid.direct,
  ];
  const specimens = [
    <span className={s.mini} key="deal">
      <span className={s.swatch} />
      <span className={s.miniCol}>
        <strong>{t.product}</strong>
        <span className={s.miniMuted}>
          {t.shop} · <span className={s.num}>{money(PRICE_PAISA, locale)}</span>
        </span>
        <span className={s.tag}>
          {money(COMMISSION_PAISA, locale)} {t.perDelivered}
        </span>
      </span>
    </span>,
    <span className={s.mini} key="share">
      <span className={s.avatar}>@</span>
      <span className={s.miniCol}>
        <strong>
          {t.handle} <span className={s.miniMuted}>{t.shared}</span>
        </strong>
        <span className={s.linkPill}>ecomsbd.com/go/{t.code}</span>
      </span>
    </span>,
    <span className={s.mini} key="order">
      <span className={s.miniCol}>
        <strong>
          {t.order} {orderNo}
        </strong>
        <span className={s.miniMuted}>
          {t.district} · COD <span className={s.num}>{money(PRICE_PAISA, locale)}</span>
        </span>
        <span className={s.tag}>
          {t.codeLabel} {t.code}
        </span>
      </span>
    </span>,
    <span className={s.mini} key="delivered">
      <Glyph name="truck" size={22} />
      <span className={s.miniCol}>
        <strong>{t.courier}</strong>
        <span className={s.miniMuted}>{orderNo}</span>
        <span className={`${s.tag} ${s.tagGood}`}>{t.delivered}</span>
      </span>
    </span>,
    <span className={s.mini} key="commission">
      <span className={s.miniCol}>
        <span className={s.metric}>+{money(COMMISSION_PAISA, locale)}</span>
        <span className={s.miniMuted}>
          {t.commission} · {t.payable}
        </span>
      </span>
    </span>,
  ];
  return (
    <section className={`${s.section} ${s.toneBand} ${s.flowSection}`} aria-labelledby="flow-title" id="flow">
      <div className={s.flowTrack}>
        <div className={s.flowSticky}>
          <div className={s.wrap}>
            <SectionHead eyebrow={t.eyebrow} title={t.title} id="flow-title" center />
            <ol className={s.flowRow}>
              {specimens.map((specimen, index) => (
                <li className={s.flowCard} key={index} style={{ ['--i' as string]: index }}>
                  <span className={s.flowStep}>
                    <span className={s.flowNum} aria-hidden="true">
                      {number(index + 1, locale)}
                    </span>
                    {t.steps[index]}
                  </span>
                  {specimen}
                  {full ? <p className={s.flowBody}>{captions[index]}</p> : null}
                </li>
              ))}
            </ol>
            {full ? null : (
              <p className={s.centerLink}>
                <Link prefetch={false} className={s.textLink} href={sitePath('/how-it-works', locale)}>
                  {t.more}
                  <Glyph name="arrow" size={18} className={s.arrow} />
                </Link>
              </p>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
