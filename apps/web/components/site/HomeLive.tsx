'use client';

import { useId, useState, useSyncExternalStore, type ReactNode } from 'react';

import { count, feeSum, pct, taka } from '@/lib/fees';
import type { HomeWords } from '@/lib/home-words';
import { choosable, planName } from '@/lib/plans';
import { moneyTimeline } from '@/lib/money-timeline';
import { BUYER_DISCOUNT_BPS, calcMonth, EARN_PAISA as EARN, PARCEL, wholeTaka } from '@/lib/site-home';
import { priceText } from '@/lib/site-price';

import h from './home.module.css';
import { useLiveConfig } from './live';
import { longDay, usePrices, type Locale } from './prices';

/**
 * The homepage's moving parts. The HTML carries both readers' words, both endings of the parcel
 * and the calculator's first answer, so the page reads without a script; these follow the
 * visitor's choices and the live prices. They get only their own words, not the site's tables.
 */

export type HomeRole = 'seller' | 'creator';
export const ROLE_KEY = 'ecomsbd.siteRole';

/** Runs before first paint: `?role=` wins, then the remembered choice; seller by default. */
export const ROLE_BOOT = `try{var e=document.currentScript.parentElement,r=new URLSearchParams(location.search).get('role')||localStorage.getItem('${ROLE_KEY}');if(r==='creator'||r==='seller')e.setAttribute('data-site-role',r)}catch(_){}`;

function rootOf(): HTMLElement | null {
  return typeof document === 'undefined' ? null : document.querySelector<HTMLElement>('[data-site-role]');
}

function subscribeRole(listener: () => void) {
  const root = rootOf();
  if (!root) return () => undefined;
  const observer = new MutationObserver(listener);
  observer.observe(root, { attributes: true, attributeFilter: ['data-site-role'] });
  return () => observer.disconnect();
}

function readRole(): HomeRole {
  return rootOf()?.getAttribute('data-site-role') === 'creator' ? 'creator' : 'seller';
}

export function pickRole(role: HomeRole) {
  rootOf()?.setAttribute('data-site-role', role);
  try {
    localStorage.setItem(ROLE_KEY, role);
  } catch {
    /* private mode: the choice lasts for this page */
  }
  const url = new URL(window.location.href);
  url.searchParams.set('role', role);
  window.history.replaceState(window.history.state, '', url);
}

function Pick<V extends string>({ label, options, value, onPick, testId }: { label: string; options: readonly (readonly [V, string])[]; value: V; onPick: (value: V) => void; testId: string }) {
  return (
    <div className={h.pick} role="group" aria-label={label} data-testid={testId} data-needs-script="">
      {options.map(([key, text]) => (
        <button key={key} type="button" aria-pressed={value === key} onClick={() => onPick(key)} data-value={key}>
          {text}
        </button>
      ))}
    </div>
  );
}

export function RoleSwitch({ t }: { t: HomeWords['role'] }) {
  const role = useSyncExternalStore(subscribeRole, readRole, () => 'seller' as HomeRole);
  return <Pick label={t.label} options={[['seller', t.seller], ['creator', t.creator]]} value={role} onPick={pickRole} testId="role-switch" />;
}

/** D10: who holds the money. `direct` until the live config says that money waits with us. */
export function Settled({ direct, escrow }: { direct: ReactNode; escrow: ReactNode }) {
  return <>{useLiveConfig()?.money.escrow_live ? escrow : direct}</>;
}

// ------------------------------------------------------ the example order ---

const ICONS = ['M4 7l8-4 8 4v10l-8 4-8-4zM4 7l8 4 8-4M12 11v10', 'M4 12v7h16v-7M12 15V4M8 8l4-4 4 4', 'M7 3h10v18H7zM10 18h4'];
const OK_ICONS = ['M5 12.5l4.5 4.5L19 7.5', 'M3 7h18v11H3zM3 11h18M7 15h3'];
const BACK_ICONS = ['M9 14l-5-5 5-5M4 9h10a6 6 0 0 1 0 12h-3', 'M6 12h12'];

function Stop({ n, icon, title, line, locale, when }: { n: number; icon: string; title: string; line: string; locale: Locale; when?: 'ok' | 'back' }) {
  return (
    <li className={h.stop} data-when={when} data-n={n}>
      <span className={h.stopMark} aria-hidden="true">
        <span>
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
            <path d={icon} />
          </svg>
          <b>{count(n, locale)}</b>
        </span>
      </span>
      <span className={h.stopText}>
        <strong>{title}</strong>
        <span>{line}</span>
      </span>
    </li>
  );
}

/** "One parcel, two endings" with the fee that counts now. */
export function Endings({ t }: { t: HomeWords['route'] }) {
  const { locale, book } = usePrices();
  const [end, setEnd] = useState<'ok' | 'back'>('ok');
  const bps = book.pricing?.seller_fee_bps ?? null;
  const fee = bps === null ? 0 : feeSum(EARN, bps).feePaisa;
  const keeps = PARCEL.pricePaisa - EARN - fee;
  const zero = taka(0, locale);
  return (
    <div className={h.route} data-end={end}>
      <div className={h.routeHead}>
        <div>
          <h2 className={h.h2} id="route-title">
            {t.title}
          </h2>
          <p>{t.line}</p>
        </div>
        <Pick label={t.pick} options={[['ok', t.ok], ['back', t.back]]} value={end} onPick={setEnd} testId="endings" />
      </div>
      <ol className={h.stops}>
        {t.stops.map((stop, i) => (
          <Stop key={stop.title} n={i + 1} icon={ICONS[i] ?? OK_ICONS[i - 3]!} {...stop} locale={locale} when={i > 2 ? 'ok' : undefined} />
        ))}
        {t.backStops.map((stop, i) => (
          <Stop key={stop.title} n={i + 4} icon={BACK_ICONS[i]!} {...stop} locale={locale} when="back" />
        ))}
      </ol>
      <div className={h.sum} aria-live="polite">
        <div data-when="ok">
          <div className={h.bar} aria-hidden="true">
            <span style={{ flexGrow: keeps }} />
            <span style={{ flexGrow: EARN }} />
            {fee ? <span style={{ flexGrow: fee }} /> : null}
          </div>
          <dl className={h.split}>
            {bps === null ? null : (
              <div>
                <dt>{t.keeps}</dt>
                <dd>{taka(keeps, locale)}</dd>
              </div>
            )}
            <div>
              <dt>{t.earns.replace('{rate}', pct(PARCEL.rateBps, locale))}</dt>
              <dd>{taka(EARN, locale)}</dd>
            </div>
            {bps === null ? null : (
              <div>
                <dt>{priceText(t.fee, undefined, book.pricing, locale)}</dt>
                <dd>{taka(fee, locale)}</dd>
              </div>
            )}
          </dl>
          <p className={h.sumNote}>{t.of.replace('{price}', taka(PARCEL.pricePaisa, locale))}</p>
        </div>
        <div data-when="back">
          <dl className={h.split}>
            <div>
              <dt>{t.commission}</dt>
              <dd>{zero}</dd>
            </div>
            <div>
              <dt>{t.feeShort}</dt>
              <dd>{zero}</dd>
            </div>
          </dl>
          <p className={h.sumNote}>{t.backLine}</p>
        </div>
      </div>
    </div>
  );
}

/** From the delivery to the money, with the days of the live settings. */
export function MoneyDays() {
  const { locale, book } = usePrices();
  const escrow = useLiveConfig()?.money.escrow_live === true;
  const { title, hint, steps } = moneyTimeline(book.timeline, locale, escrow);
  return (
    <div className={h.days} data-testid="money-days">
      <h3>{title}</h3>
      <p>{hint}</p>
      <ol>
        {steps.map((step) => (
          <li key={step.key}>
            <strong>{step.title}</strong>
            <span>{step.line}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

// ----------------------------------------------------------- live numbers ---

/** D11: open deals and checked creators, only when both counts are there. Nothing keeps the place. */
export function LiveStrip({ t, locale }: { t: HomeWords['live']; locale: Locale }) {
  const counts = useLiveConfig()?.counts;
  if (counts?.live_deals == null || counts.creators == null) return null;
  return (
    <p className={h.live} data-testid="live-strip">
      <span>{t.label}</span>
      <strong>{t.deals.replace('{n}', count(counts.live_deals, locale))}</strong>
      <strong>{t.creators.replace('{n}', count(counts.creators, locale))}</strong>
    </p>
  );
}

// ------------------------------------------------------------- calculator ---

export const CALC = {
  price: { min: 300, max: 6000, step: 50, start: 1800 },
  rate: { min: 5, max: 25, step: 1, start: 12 },
  week: { min: 1, max: 100, step: 1, start: 8 },
} as const;

function Slider({ label, text, range, value, onChange }: { label: string; text: string; range: { min: number; max: number; step: number }; value: number; onChange: (value: number) => void }) {
  const id = useId();
  return (
    <div className={h.slider}>
      <label htmlFor={id}>{label}</label>
      <output htmlFor={id}>{text}</output>
      <input id={id} type="range" min={range.min} max={range.max} step={range.step} value={value} aria-valuetext={text} onChange={(event) => onChange(Number(event.target.value))} />
    </div>
  );
}

/** D13: what a month could look like, for a shop with the fee of Free, for a creator without one. */
export function MonthCalc({ t }: { t: HomeWords['calc'] }) {
  const { locale, book } = usePrices();
  const [price, setPrice] = useState<number>(CALC.price.start);
  const [rate, setRate] = useState<number>(CALC.rate.start);
  const [week, setWeek] = useState<number>(CALC.week.start);
  const bps = book.pricing?.seller_fee_bps ?? null;
  const month = calcMonth(price, rate, week, bps ?? 0);
  const whole = (paisa: number) => taka(wholeTaka(paisa), locale);
  const values = { commission: whole(month.commissionPaisa), fee: whole(month.feePaisa), total: whole(month.totalPaisa), off: pct(BUYER_DISCOUNT_BPS, locale), orders: count(Math.round(month.orders), locale) };
  const say = (text: string, payout?: string) => priceText(text, payout, book.pricing, locale, values);
  const side = (role: HomeRole, big: number, line: string) => (
    <div data-for={role}>
      <h2 className={h.h2}>{t[role].title}</h2>
      <p className={h.calcSub}>{t[role].sub}</p>
      <div aria-live="polite" aria-atomic="true">
        <p className={h.calcLabel}>{t[role].label}</p>
        <strong className={h.calcBig} data-testid={role === 'seller' ? 'calc-sales' : 'calc-earn'}>
          {whole(big)}
        </strong>
        <p className={h.calcLine}>{line}</p>
      </div>
    </div>
  );
  return (
    <div className={h.calc} data-testid="month-calc">
      <div>
        {side('seller', month.salesPaisa, say(bps === null ? t.seller.lineNoFee : t.seller.line))}
        {side('creator', month.commissionPaisa, say(t.creator.line, t.creator.linePayout))}
      </div>
      <div className={h.calcBox}>
        <Slider label={t.price} text={whole(price * 100)} range={CALC.price} value={price} onChange={setPrice} />
        <Slider label={t.rate} text={pct(rate * 100, locale)} range={CALC.rate} value={rate} onChange={setRate} />
        <Slider label={t.week} text={t.weekValue.replace('{n}', count(week, locale))} range={CALC.week} value={week} onChange={setWeek} />
        <p>{say(t.note)}</p>
      </div>
    </div>
  );
}

// -------------------------------------------------------------------- fee ---

/** The fee in one look: what each plan costs, and the offer for a first deal while it runs. */
export function FeeGlance({ t, link }: { t: HomeWords['fee']; link: ReactNode }) {
  const { locale, book } = usePrices();
  if (!book.pricing) return null;
  const say = (text: string, payout: string) => priceText(text, payout, book.pricing, locale);
  const plans = choosable(book.pricing.plans);
  const offer = book.offers.find((one) => one.type === 'WELCOME_DEAL');
  return (
    <div className={h.fee}>
      <div>
        <h2 className={h.h2} id="fee-title">
          {say(t.title, t.titlePayout)}
        </h2>
        <p>{say(t.line, t.linePayout)}</p>
        {offer ? (
          <p className={h.offer} data-testid="home-offer">
            <strong>{locale === 'bn' ? offer.rule_bn : offer.rule_en}</strong> {t.until.replace('{date}', longDay(offer.ends_at, locale))}
            {offer.needs_phone ? ` ${t.who}` : null}
          </p>
        ) : null}
      </div>
      <div>
        <dl className={h.plans}>
          {plans.length ? (
            plans.map((plan) => (
              <div key={plan.code} data-plan={plan.code}>
                <dt>{planName(plan, locale)}</dt>
                <dd>{pct(plan.seller_fee_bps, locale)}</dd>
                <dd>{t.month.replace('{price}', taka(plan.price_monthly_paisa, locale))}</dd>
              </div>
            ))
          ) : (
            <div>
              <dt>ecomsbd</dt>
              <dd>{priceText('{fee}', undefined, book.pricing, locale)}</dd>
            </div>
          )}
        </dl>
        <p className={h.feeLink}>{link}</p>
      </div>
    </div>
  );
}
