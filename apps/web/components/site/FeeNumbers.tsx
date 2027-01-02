'use client';

import { useState } from 'react';

import type { FeeWords } from '@/lib/fee-words';
import { count, feeSum, pct, taka } from '@/lib/fees';
import { bestPlan, choosable, planMonth, planName, type Plan } from '@/lib/plans';
import { comingFees, priceText, sliderEnd } from '@/lib/site-price';

import { Glyph } from './glyphs';
import { WhenLive } from './live';
import { longDay, PriceText, usePrices, type Locale } from './prices';
import f from './fees.module.css';

/** The parts of `/fees` that are mostly numbers. All of them read `usePrices()`. */

const say = (text: string, values: Record<string, string>) => text.replace(/\{(\w+)\}/g, (_all, key: string) => values[key] ?? '');

/** What the slider starts with, and its step (taka a month paid to creators). */
const START = 10_000;
const STEP = 500;

type Links = { free: string; paid: string };

function PlanCard({ plan, best, deals, t, locale, links }: { plan: Plan; best: boolean; deals: number; t: FeeWords; locale: Locale; links: Links }) {
  const name = planName(plan, locale);
  const price = taka(plan.price_monthly_paisa, locale);
  const fee = pct(plan.seller_fee_bps, locale);
  const total = planMonth(plan, deals);
  const free = plan.price_monthly_paisa === 0;
  const points = [
    say(t.rate, { fee }),
    say(t.units, { sms: count(plan.sms_segments, locale), calls: count(plan.auto_calls, locale) }),
    say(t.ai, { n: count(plan.ai_parse_monthly, locale) }),
    ...(plan.trial_days ? [say(t.trial, { n: count(plan.trial_days, locale) })] : []),
    ...(plan.priority_support ? [t.priority] : []),
  ];
  return (
    <article className={f.plan} data-plan={plan.code} data-best={best ? '' : undefined}>
      <h2>
        {name} <span className={f.best}>{best ? t.best : ''}</span>
      </h2>
      <p className={f.price}>
        <strong>{price}</strong> <span>{t.month}</span>
        <span>{free ? t.noCard : say(t.year, { price: taka(plan.price_yearly_paisa, locale) })}</span>
      </p>
      <p className={f.cost}>
        <span>{t.cost}</span>
        <strong data-testid={`cost-${plan.code}`}>{taka(total, locale)}</strong>
        <span>{free ? say(t.howFree, { fee, deals: taka(deals, locale) }) : say(t.howPaid, { price, fee: taka(total - plan.price_monthly_paisa, locale) })}</span>
      </p>
      <ul>
        {points.map((point) => (
          <li key={point}>
            <Glyph name="check" size={20} />
            <span>{point}</span>
          </li>
        ))}
      </ul>
      <a className={best ? f.go : f.plain} href={free ? links.free : links.paid} data-cta="seller" data-cta-pos="split">
        {say(free ? t.cta.free : plan.trial_days ? t.cta.trial : t.cta.paid, { name })}
      </a>
    </article>
  );
}

/** The question, the slider and the three plans: the cheapest at that amount is marked. */
export function FeePlans({ t, links }: { t: FeeWords; links: Links }) {
  const { locale, book } = usePrices();
  const [amount, setAmount] = useState(START);
  const plans = choosable(book.pricing?.plans ?? []);
  const pick = plans.length > 1;
  const deals = amount * 100;
  const best = bestPlan(plans, deals);
  const shown = taka(deals, locale);
  return (
    <>
      <section className={f.head} data-pick={pick ? '' : undefined} id="calculator">
        <div className={f.wrap}>
          <div>
            <h1 id="page-title">{t.title}</h1>
            <p>{priceText(t.lead, t.leadPayout, book.pricing, locale)}</p>
          </div>
          {pick ? (
            <div className={f.slider}>
              <label htmlFor="fee-month">{t.ask}</label>
              <output htmlFor="fee-month">{shown}</output>
              <input id="fee-month" type="range" min={0} max={sliderEnd(plans) / 100} step={STEP} value={amount} aria-valuetext={shown} onChange={(event) => setAmount(Number(event.target.value))} />
            </div>
          ) : book.pricing ? (
            <p className={f.slider}>
              <strong>{priceText('{fee}', undefined, book.pricing, locale)}</strong>
              <span>{priceText(t.rate, undefined, book.pricing, locale)}</span>
            </p>
          ) : null}
        </div>
      </section>
      {pick ? (
        <section className={f.plans} aria-label={t.plans} id="plans">
          {plans.map((plan) => (
            <PlanCard key={plan.code} plan={plan} best={best?.code === plan.code} deals={deals} t={t} locale={locale} links={links} />
          ))}
          <p className={f.available}>
            {book.pricing?.since ? `${say(t.since, { date: longDay(book.pricing.since, locale) })} ` : ''}
            {t.available}
          </p>
          <p className={f.spoken} aria-live="polite">
            {best ? say(t.bestNow, { name: planName(best, locale), total: taka(planMonth(best, deals), locale) }) : ''}
          </p>
        </section>
      ) : null}
    </>
  );
}

/** The advertised offers, in their own words. One end date for all stands in the title. */
export function FeeOffers({ t }: { t: FeeWords }) {
  const { locale, book } = usePrices();
  if (!book.offers.length) return null;
  const days = new Set(book.offers.map((offer) => longDay(offer.ends_at, locale)));
  const one = days.size === 1;
  return (
    <section className={`${f.wrap} ${f.block}`} aria-labelledby="offers-title" id="offers">
      <h2 id="offers-title">{one ? say(t.offers, { date: [...days][0]! }) : t.offersNow}</h2>
      <div className={f.offers} data-testid="site-offers">
        {book.offers.map((offer) => (
          <p key={offer.id}>
            <strong>{locale === 'bn' ? offer.name_bn : offer.name_en}</strong>
            {locale === 'bn' ? offer.rule_bn : offer.rule_en} {one ? null : say(t.until, { date: longDay(offer.ends_at, locale) })}
            {offer.needs_phone ? ` ${t.who}` : null}
          </p>
        ))}
      </div>
    </section>
  );
}

/** One order and one reel, counted with the fee of Free. */
const ORDER_PAISA = 21_600;
const REEL_PAISA = 300_000;

export function FeeExamples({ t }: { t: FeeWords['examples'] }) {
  const { locale, book } = usePrices();
  if (!book.pricing) return null;
  const bps = book.pricing.seller_fee_bps;
  const row = (deal: number, name: React.ReactNode, back: string) => {
    const sum = feeSum(deal, bps);
    return (
      <tr>
        <th scope="row">{name}</th>
        <td data-label={t.gets}>{taka(deal, locale)}</td>
        <td data-label={priceText(t.fee, undefined, book.pricing, locale)}>{taka(sum.feePaisa, locale)}</td>
        <td data-label={t.pays}>
          <strong>{taka(sum.totalPaisa, locale)}</strong>
        </td>
        <td data-label={t.back}>{back}</td>
      </tr>
    );
  };
  const reel = taka(REEL_PAISA, locale);
  return (
    <section className={`${f.wrap} ${f.block}`} aria-labelledby="examples-title" id="examples">
      <h2 id="examples-title">{book.pricing.plans.length ? t.title : t.titleBare}</h2>
      <table className={f.examples} data-testid="fees-examples">
        <thead>
          <tr>
            <td />
            <th scope="col">{t.gets}</th>
            <th scope="col">
              <PriceText text={t.fee} />
            </th>
            <th scope="col">{t.pays}</th>
            <th scope="col">{t.back}</th>
          </tr>
        </thead>
        <tbody>
          {row(ORDER_PAISA, say(t.order, { price: taka(ORDER_PAISA, locale) }), taka(0, locale))}
          {row(REEL_PAISA, <WhenLive feature="paid_work" live={say(t.reel, { price: reel })} until={say(t.reelSoon, { price: reel })} />, t.notOrders)}
        </tbody>
      </table>
    </section>
  );
}

/** The Pricing Book gives the bonus for each ৳1,000 of creator deals. */
const BONUS_STEP_PAISA = 100_000;

/** What the design has no place for: what is free, the bonus, the packs, and a change to come. */
export function FeeMore({ t }: { t: FeeWords['more'] }) {
  const { locale, book } = usePrices();
  if (!book.pricing) return null;
  const { benefits, ad_bonus: bonus, packs } = book.pricing;
  const later = (code: string) => book.next?.plans.find((plan) => plan.code === code)?.seller_fee_bps;
  const [free, growth, pro] = [later('free') ?? book.next?.seller_fee_bps, later('starter'), later('pro')];
  const rate = (bps?: number) => (bps === undefined ? '' : pct(bps, locale));
  const change = comingFees(book.pricing, book.next);
  return (
    <section className={`${f.wrap} ${f.block}`} aria-labelledby="more-title" id="workstation">
      <h2 id="more-title">{t.title}</h2>
      {book.next && free !== undefined && (change.seller || change.payout) ? (
        <p className={f.next} data-testid="fees-next">
          <strong>{say(t.next.title, { date: longDay(book.next.effective_from, locale) })}</strong>
          {[
            change.seller && say(growth !== undefined && pro !== undefined ? t.next.line : t.next.bare, { free: rate(free), growth: rate(growth), pro: rate(pro) }),
            change.payout && say(t.next.payout, { payout: rate(book.next.payout_fee_bps) }),
          ]
            .filter(Boolean)
            .join(' ')}
        </p>
      ) : null}
      <div className={f.more}>
        <p>
          <strong>{t.free.title}</strong>
          {t.free.line}
        </p>
        {benefits.metered ? (
          <p>
            <strong>{t.bonus.title}</strong>
            {say(t.bonus.line, { step: taka(BONUS_STEP_PAISA, locale), sms: count(bonus.sms_per_1000, locale), calls: count(bonus.calls_per_1000, locale) })}
          </p>
        ) : (
          <p>
            <strong>{t.now.title}</strong>
            {t.now.line}
          </p>
        )}
        {benefits.metered && packs.length ? (
          <div id="credits">
            <strong>{t.packs.title}</strong>
            <p>{t.packs.line}</p>
            <dl data-testid="fees-packs">
              {packs.map((pack) => (
                <div key={pack.code}>
                  <dt>{locale === 'bn' ? pack.name_bn : pack.name_en}</dt>
                  <dd>{taka(pack.price_paisa, locale)}</dd>
                </div>
              ))}
            </dl>
          </div>
        ) : null}
      </div>
    </section>
  );
}
