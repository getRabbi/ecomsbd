'use client';

import '@/lib/seller-register';
import '@/components/studio/studio.css';
import '../seller.css';
import { useEffect, useState } from 'react';

import { CodeField } from '@/components/fees/CodeField';
import { CreditBars } from '@/components/fees/CreditBars';
import { CreditNow } from '@/components/fees/CreditNow';
import { EpsStrip } from '@/components/fees/EpsStrip';
import { FeeChangeBanner } from '@/components/fees/FeeChangeBanner';
import { Offers } from '@/components/fees/Offers';
import { OnlineHistory } from '@/components/fees/OnlineHistory';
import { PackShop } from '@/components/fees/PackShop';
import { PhoneUnlock } from '@/components/fees/PhoneUnlock';
import { CurrentLine, PayPlan } from '@/components/fees/PlansCard';
import { Referral } from '@/components/Referral';
import { PageHeader } from '@/components/shell';
import { SidePanel } from '@/components/studio/SidePanel';
import { Holding, Panel, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { feesCopy, notUsableKeys, pct, type MyOffers, type Packs } from '@/lib/fees';
import { onlineCopy } from '@/lib/online-pay';
import { errorMessage } from '@/lib/orders';
import { CALC_DEFAULT_PAISA, choosable, planAdvice, planMonth, planName, plansCopy, type Plan, type PlanOptions } from '@/lib/plans';
import { formatDate } from '@/lib/money';
import { useShop } from '@/lib/shop';
import { parseSiteConfig } from '@/lib/site-config';
import { useApi } from '@/lib/useApi';

/** The slider: ৳0 to ৳70,000 in steps of ৳500 (Plans.dc.html), further for a shop that pays more. */
const STEP = 50_000;
const TOP = 7_000_000;

/** Plan and fee (Plans.dc.html, PhonePlans.dc.html, D19): the cheapest plan from what the shop pays
 *  creators; nobody is moved without their own click. Then packs, offers and codes. */
export function SellerPlan() {
  const { t, locale } = useSums();
  const { can, permissions } = useShop();
  const owner = can('billing.manage');
  const options = useApi<PlanOptions>(owner ? '/billing/plan-options' : null);
  const packs = useApi<Packs>(owner ? '/billing/packs' : null);
  const offers = useApi<MyOffers>(permissions ? '/promotions/mine' : null);
  const ready = Boolean(options.data && packs.data);
  // Old links name a part of the page; it is there only once its data is.
  useEffect(() => {
    if (ready && window.location.hash) document.getElementById(window.location.hash.slice(1))?.scrollIntoView();
  }, [ready]);
  const reload = () => {
    options.reload();
    packs.reload();
  };
  return (
    <>
      <PageHeader title={t('s.plan.title')} subtitle={t('s.plan.sub')} />
      <div className="content">
        <div className="sf-page sl-plans">
          <FeeChangeBanner />
          {permissions && !owner ? <p className="sf-soft">{t('s.plan.owner')}</p> : null}
          {options.error && !options.data ? <ErrorState error={options.error} onRetry={options.reload} /> : null}
          {owner && !options.data && !options.error ? <Holding height={420} /> : null}
          {options.data ? <Choose options={options.data} onChanged={reload} /> : null}
          {owner && packs.data ? <PacksCard packs={packs.data} onChanged={packs.reload} /> : null}
          {offers.data ? (
            <Panel title={t('s.plan.offers')}>
              <Offers mine={offers.data} onChanged={offers.reload} />
              {owner ? (
                <CodeField
                  context={{ place: 'WORKSTATION' }}
                  onUsed={() => {
                    packs.reload();
                    offers.reload();
                  }}
                />
              ) : null}
            </Panel>
          ) : null}
          {owner ? <OnlineHistory /> : null}
          {owner && packs.data?.online?.available ? <EpsStrip label={onlineCopy[locale].strip} className="onlinepay__strip" /> : null}
          {/* Renders nothing unless the server offers it. */}
          <Referral />
        </div>
      </div>
    </>
  );
}

function Choose({ options, onChanged }: { options: PlanOptions; onChanged: () => void }) {
  const { t, locale, money } = useSums();
  const real = options.deal_value_30d_paisa;
  const start = real || CALC_DEFAULT_PAISA;
  const [deals, setDeals] = useState(start);
  const [paying, setPaying] = useState<Plan | null>(null);
  const plans = choosable(options.plans);
  const advice = planAdvice(plans, deals);
  const top = Math.max(TOP, Math.ceil(start / STEP) * STEP);
  return (
    <>
      <section className="sl-calc" id="plans" aria-label={t('s.plan.how')} data-testid="plan-calc">
        <label>
          <span>{t('s.plan.how')}</span>
          <b>{money(deals)}</b>
          <input type="range" min={0} max={top / 100} step={STEP / 100} value={deals / 100} aria-label={t('s.plan.slide')} aria-valuetext={money(deals)} onChange={(event) => setDeals(Number(event.target.value) * 100)} data-testid="plan-slider" />
          <small>{t(real ? 's.plan.yours' : 's.plan.example')}{real && deals !== real ? `: ${money(real)}` : ''}</small>
        </label>
        {advice ? (
          <p role="status" data-testid="plan-advice">
            <b>{t('s.plan.cheapest', { plan: planName(advice.best, locale) })}</b>
            <span>
              {[
                advice.saves ? t('s.plan.save', { plan: planName(advice.saves.than, locale), sum: money(advice.saves.paisa) }) : null,
                advice.next ? t('s.plan.from', { plan: planName(advice.next.plan, locale), sum: money(advice.next.from) }) : t('s.plan.most'),
              ]
                .filter(Boolean)
                .join(' ')}
            </span>
          </p>
        ) : null}
      </section>
      <div className="sl-planrow">
        {plans.map((plan, index) => (
          <PlanCard key={plan.code} plan={plan} below={plans[index - 1] ?? null} deals={deals} best={advice?.best.code === plan.code} options={options} onPay={() => setPaying(plan)} onChanged={onChanged} />
        ))}
      </div>
      <CurrentLine options={options} />
      <p className="sf-soft">{t('s.plan.parts')}</p>
      <PricesSince />
      {paying ? <PayFor plan={paying} options={options} onClose={() => setPaying(null)} onPaid={onChanged} /> : null}
    </>
  );
}

/** Since when the prices count; nothing while the price book does not say. */
function PricesSince() {
  const { t, locale } = useSums();
  const site = useApi<unknown>('/public/site-config');
  const since = site.data ? parseSiteConfig(site.data).pricing?.since : null;
  return (
    <p className="sf-soft" data-testid="plan-since">
      {since ? `${t('s.plan.since', { date: formatDate(since, { locale }) })} ` : ''}
      {t('s.plan.vat')}
    </p>
  );
}

function PlanCard({ plan, below, deals, best, options, onPay, onChanged }: { plan: Plan; below: Plan | null; deals: number; best: boolean; options: PlanOptions; onPay: () => void; onChanged: () => void }) {
  const { t, locale, money, count } = useSums();
  const { current, trial, features } = options;
  const name = planName(plan, locale);
  const mine = current.plan === plan.code;
  const price = plan.price_monthly_paisa;
  const total = planMonth(plan, deals);
  // Said on the plan itself: a line that does not run for this shop yet is not sold as if it did.
  const soon = [features?.auto_calls === false ? t('s.plan.soonCalls') : null, features?.ai_parse === false ? t('s.plan.soonAi') : null].filter(Boolean).join(', ');
  const perks = [
    t('s.plan.fee', { rate: pct(plan.seller_fee_bps, locale) }),
    t('s.plan.sms', { sms: count(plan.sms_segments), calls: count(plan.auto_calls) }),
    t('s.plan.ai', { count: count(plan.ai_parse_monthly) }),
    below && below.code !== 'free' ? t('s.plan.all', { plan: planName(below, locale) }) : null,
    plan.priority_support ? t('s.plan.priority') : null,
    plan.code === 'free' ? t('s.plan.tools') : null,
    trial.plan === plan.code && trial.days && trial.reason !== 'NO_TRIAL' && trial.reason !== 'USED' ? t('s.plan.trial', { n: trial.days }) : null,
  ].filter(Boolean);
  return (
    <article className="sf-card sl-planbox" data-best={best || undefined} data-testid={`plan-${plan.code}`}>
      <h2>{name}</h2>
      <p>
        <b className="sl-planbox__price">{money(price)}</b> <span className="sf-soft">{t('s.plan.month')}</span>
      </p>
      <p className="sf-soft">{price ? t('s.plan.year', { sum: money(plan.price_yearly_paisa) }) : t('s.plan.noCard')}</p>
      <p className="sl-planbox__cost">
        {t('s.plan.would')}
        <b>{money(total)}</b>
        <small data-testid="plan-total">{t('s.plan.total', { sum: money(deals), total: money(deals + total) })}</small>
        <small>{price ? t('s.plan.both', { price: money(price), fee: money(total - price) }) : t('s.plan.just', { rate: pct(plan.seller_fee_bps, locale), sum: money(deals) })}</small>
      </p>
      <ul>
        {perks.map((perk) => (
          <li key={perk}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#0a6b4b" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="m5 12.5 4.5 4.5L19 7.5" />
            </svg>
            <span>{perk}</span>
          </li>
        ))}
      </ul>
      {soon ? (
        <p className="sf-soft" data-testid="plan-soon">
          {t('s.plan.soon', { what: soon })}
        </p>
      ) : null}
      <PlanAction plan={plan} mine={mine} best={best} options={options} onPay={onPay} onChanged={onChanged} />
    </article>
  );
}

/** One button per plan: the free days once, else paying for it, else what happens. */
function PlanAction({ plan, mine, best, options, onPay, onChanged }: { plan: Plan; mine: boolean; best: boolean; options: PlanOptions; onPay: () => void; onChanged: () => void }) {
  const { t, locale } = useSums();
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { current, trial } = options;
  const c = plansCopy[locale];
  const name = planName(plan, locale);
  const look = `sf-btn sf-btn--big ${best ? 'sf-btn--main' : ''}`;
  // Two ways to pay, each with its own switch: either one is enough.
  const open = options.available || options.online?.available === true;
  // Google Play and bKash renew their own plans; paying here as well would be paying twice.
  const renewsElsewhere = mine && current.source !== 'manual_admin' && !current.trial;
  if (plan.code === 'free') return <p className="sl-planbox__now">{t(mine ? 's.plan.on' : 's.plan.toFree', { plan: name })}</p>;
  if (options.pay_with !== 'TRX_ID') return <p className="sl-planbox__now">{mine ? t('s.plan.on', { plan: name }) : c.webOnly}</p>;
  const free = trial.plan === plan.code && trial.days > 0 && (trial.reason === null || trial.reason === 'PHONE') && !mine;

  async function start() {
    setBusy(true);
    setError(null);
    try {
      await api.post('/billing/plans/trial', {});
      setAsking(false);
      onChanged();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  const label = t('s.plan.try', { plan: name, n: trial.days });
  return (
    <div className="sl-planbox__act">
      {mine ? <p className="sl-planbox__now">{t('s.plan.on', { plan: name })}</p> : null}
      {free ? (
        <button type="button" className={look} disabled={busy || (trial.reason === null && !trial.available)} onClick={() => (trial.reason === 'PHONE' ? setAsking(true) : void start())} data-testid="plan-trial">
          {label}
        </button>
      ) : null}
      {renewsElsewhere ? null : open ? (
        <button type="button" className={free ? 'sf-link' : look} onClick={onPay} data-testid={`plan-pay-${plan.code}`}>
          {t(mine ? (current.trial ? 's.plan.keep' : 's.plan.renew') : 's.plan.choose', { plan: name })}
        </button>
      ) : (
        <p className="sf-soft" data-testid="plan-pay-off">
          {c.payOff}
        </p>
      )}
      {error ? (
        <p className="sf-bad" role="alert">
          {error}
        </p>
      ) : null}
      {asking ? (
        <SidePanel title={label} back={t('s.plan.title')} onClose={() => setAsking(false)}>
          <p>{c.trialPhone}</p>
          <PhoneUnlock offer={{ name_en: label, name_bn: label }} onDone={() => void start()} />
        </SidePanel>
      ) : null}
    </div>
  );
}

function PayFor({ plan, options, onClose, onPaid }: { plan: Plan; options: PlanOptions; onClose: () => void; onPaid: () => void }) {
  const { t, locale, money } = useSums();
  const [period, setPeriod] = useState<'MONTHLY' | 'YEARLY'>('MONTHLY');
  const c = plansCopy[locale];
  return (
    <SidePanel title={t('s.plan.choose', { plan: planName(plan, locale) })} back={t('s.plan.title')} onClose={onClose}>
      <div className="sf-chips" role="group" aria-label={t('s.plan.period')}>
        {(['MONTHLY', 'YEARLY'] as const).map((value) => (
          <button key={value} type="button" aria-pressed={period === value} onClick={() => setPeriod(value)} data-testid={`plan-period-${value}`}>
            {value === 'MONTHLY' ? c.monthly : c.yearly}, {money(value === 'MONTHLY' ? plan.price_monthly_paisa : plan.price_yearly_paisa)}
          </button>
        ))}
      </div>
      <PayPlan key={period} plan={plan} period={period} options={options} onPaid={onPaid} />
    </SidePanel>
  );
}

/** SMS and call packs: the price of each, and one way to buy it. */
function PacksCard({ packs, onChanged }: { packs: Packs; onChanged: () => void }) {
  const { t, locale, money } = useSums();
  const [buying, setBuying] = useState<string | null>(null);
  const c = feesCopy[locale];
  const open = (packs.available || packs.online?.available === true) && packs.packs.length > 0;
  const callsOff = packs.packs.some((pack) => pack.switched_off);
  const why = packs.unavailable_reason === 'FREE_NOW' ? c.packsFree : packs.unavailable_reason === 'NO_ACCOUNTS' ? c.packsNoNumber : c.packsOff;
  return (
    <section className="sf-card" id="top-up" data-testid="packs-card">
      <div className="sf-head">
        <h2>{t('s.plan.packs')}</h2>
      </div>
      <CreditBars />
      <details className="sf-more">
        <summary>{t('s.plan.left')}</summary>
        <CreditNow credit={packs.credit} />
      </details>
      <ul className="sl-topups">
        {packs.packs.map((pack) => (
          <li key={pack.code}>
            <span>
              <b>{locale === 'bn' ? pack.name_bn : pack.name_en}</b>
              <small>{money(pack.price.amount_paisa - pack.discount_paisa)}</small>
            </span>
            {open ? (
              <button type="button" className="sf-btn" onClick={() => setBuying(pack.code)} data-testid="pack-buy">
                {t('s.plan.buy')}
              </button>
            ) : null}
          </li>
        ))}
        {(packs.not_usable ?? []).map((pack) => (
          <li key={pack.code} className="sf-soft" data-testid="pack-not-usable">
            <span>
              <b>{locale === 'bn' ? pack.name_bn : pack.name_en}</b>
            </span>
          </li>
        ))}
      </ul>
      {notUsableKeys(packs).map((key) => (
        <p key={key} className="sf-soft" data-testid={`packs-${key}`}>
          {c[key]}
        </p>
      ))}
      {callsOff && open ? <p className="sf-soft">{c.callsOff}</p> : null}
      {open || packs.packs.length > 0 || !packs.not_usable?.length ? <p className="sf-soft">{open ? t('s.plan.packLine') : why}</p> : null}
      {buying ? (
        <SidePanel title={t('s.plan.packs')} back={t('s.plan.title')} onClose={() => setBuying(null)}>
          <PackShop key={buying} data={packs} start={buying} onChanged={onChanged} />
        </SidePanel>
      ) : null}
    </section>
  );
}
