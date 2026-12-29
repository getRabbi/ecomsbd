
import { PlanCalc } from '@/components/fees/PlanCalc';
import { feeSum } from '@/lib/fees';
import { money, number, percent, toBangla } from '@/lib/network';
import { CALC_DEFAULT_PAISA, choosable, planName, plansCopy } from '@/lib/plans';
import { getSiteConfig, perRequest } from '@/lib/site-api';
import { paidWorkLive, type SiteConfig } from '@/lib/site-config';
import { fillCopy, siteCopy, type SiteLocale } from '@/lib/site-copy';

import { FAQ } from './FAQ';
import { FeeCalc } from './FeeCalc';
import { FeeTable } from './FeeTable';
import { PageHead, Payout, payoutAnswer, SectionHead, type FaqItem } from './parts';
import { SiteShell } from './SiteChrome';
import { SAMPLE } from './Specimens';
import { StatusBadge } from './StatusBadge';
import s from './site.module.css';

/**
 * WP-S1b: ecomsbd.com/fees and /bn/fees. The fee table is the home's, from the
 * site config; the explainer's examples are worked out from the same fees, so
 * no number on this page is typed by hand. Without an answer from the API the
 * page explains the models and shows no numbers.
 */

/** A sample hire price for the example: one video segment. */
const SAMPLE_HIRE_PAISA = 300_000;

/** The Pricing Book gives the bonus for each ৳1,000 of creator deals. */
const BONUS_STEP_TAKA = 1000;

function Explainer({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].feesPage;
  const pricing = config.pricing;
  const payout = siteCopy[locale].payout;
  const words = (free: string, fee: string, values?: Record<string, string>) => <Payout free={free} fee={fee} config={config} locale={locale} values={values} />;
  const example = (paisa: number, free: string, fee = free) => {
    if (!pricing) return null;
    const sum = feeSum(paisa, pricing.seller_fee_bps);
    return words(free, fee, { price: money(paisa, locale), fee: money(sum.feePaisa, locale), total: money(sum.totalPaisa, locale) });
  };
  const cards = [
    {
      key: 'commission',
      name: t.models.commission.name,
      who: words(t.models.commission.who, payout.who),
      body: t.models.commission.body,
      example: example(SAMPLE.perDeliveredPaisa, t.models.commission.example),
      status: config.status.commission,
      feature: 'commission',
    },
    {
      key: 'hire',
      name: t.models.hire.name,
      who: words(t.models.hire.who, payout.who),
      body: t.models.hire.body,
      example: example(SAMPLE_HIRE_PAISA, t.models.hire.example, payout.hireExample),
      status: paidWorkLive(config) ? ('LIVE' as const) : ('EARLY_ACCESS' as const),
      feature: 'paid_work',
    },
    {
      key: 'billing',
      name: t.models.billing.name,
      who: t.models.billing.who,
      body: config.money.escrow_live ? words(t.models.billing.escrow, payout.billingEscrow) : t.models.billing.direct,
      example: null,
      status: null,
      feature: null,
    },
    {
      key: 'change',
      name: t.models.change.name,
      who: null,
      body: t.models.change.body,
      example: null,
      status: null,
      feature: null,
    },
  ];
  return (
    <section className={s.section} aria-labelledby="models-title" id="models">
      <div className={s.wrap}>
        <SectionHead eyebrow={t.modelsEyebrow} title={t.modelsTitle} id="models-title" />
        <div className={s.explainGrid}>
          {cards.map((card) => (
            <article className={s.explainCard} key={card.key} aria-labelledby={`model-${card.key}`}>
              <div className={s.explainTop}>
                <h3 className={s.h3} id={`model-${card.key}`}>
                  {card.name}
                </h3>
                {card.status && card.feature ? <StatusBadge value={card.status} locale={locale} feature={card.feature} /> : null}
              </div>
              {card.who ? (
                <p className={s.explainWho}>
                  <strong>{t.whoLabel}:</strong> {card.who}
                </p>
              ) : null}
              <p className={s.body}>{card.body}</p>
              {card.example ? (
                <p className={s.example}>
                  <strong>{t.exampleLabel}</strong>
                  {card.example}
                </p>
              ) : null}
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}

/** What every shop has for free; SMS and calls as the Pricing Book says. */
function Benefits({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].feesPage.benefits;
  const pricing = config.pricing;
  if (!pricing) return null;
  const { benefits, ad_bonus: bonus } = pricing;
  const messages = (count: number) => (benefits.metered ? fillCopy(t.monthly, { n: number(count, locale) }) : t.freeNow);
  const rows: [string, string][] = [
    [t.orders, t.unlimited],
    [t.couriers, t.unlimited],
    [t.team, t.unlimited],
    [t.reports, t.unlimited],
    [t.sms, messages(benefits.sms_segments)],
    [t.calls, messages(benefits.auto_calls)],
  ];
  return (
    <section className={s.section} aria-labelledby="benefits-title" id="workstation">
      <div className={s.wrap}>
        <SectionHead eyebrow={t.eyebrow} title={t.title} id="benefits-title" />
        <dl className={`${s.planRows} ${s.explainCard}`}>
          {rows.map(([name, value]) => (
            <div className={s.planRow} key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        {benefits.metered ? (
          <p className={s.body}>
            {fillCopy(t.bonus, {
              step: number(BONUS_STEP_TAKA, locale),
              sms: number(bonus.sms_per_1000, locale),
              calls: number(bonus.calls_per_1000, locale),
            })}
          </p>
        ) : null}
      </div>
    </section>
  );
}

/**
 * Plans (PLANS_PROMPT.md Q3): Free, Growth and Pro side by side, the calculator and the packs.
 * Every number is the site config's; an API without plans shows only Free's line above.
 */
function Plans({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].feesPage.plans;
  const pricing = config.pricing;
  const plans = pricing ? choosable(pricing.plans) : [];
  if (!pricing || plans.length < 2) return null;
  // Grouped, as money is: 10,000 / ১০,০০০.
  const n = (value: number) => (locale === 'bn' ? toBangla(value.toLocaleString('en-US')) : value.toLocaleString('en-US'));
  const rows: [string, (plan: (typeof plans)[number]) => string][] = [
    [t.month, (plan) => (plan.price_monthly_paisa ? money(plan.price_monthly_paisa, locale) : t.free)],
    [t.year, (plan) => (plan.price_yearly_paisa ? money(plan.price_yearly_paisa, locale) : t.free)],
    [t.fee, (plan) => percent(plan.seller_fee_bps, locale)],
    [t.sms, (plan) => n(plan.sms_segments)],
    [t.calls, (plan) => n(plan.auto_calls)],
    [t.ai, (plan) => n(plan.ai_parse_monthly)],
    [t.priority, (plan) => (plan.priority_support ? t.yes : t.no)],
  ];
  const next = pricing.next;
  const later = (code: string) => next?.plans.find((plan) => plan.code === code)?.seller_fee_bps;
  return (
    <section className={s.section} aria-labelledby="plans-title" id="plans">
      <div className={s.wrap}>
        <SectionHead eyebrow={t.eyebrow} title={t.title} id="plans-title" />
        <p className={s.lead}>{t.line}</p>
        <div style={{ overflowX: 'auto' }}>
          <table className={s.table} data-testid="fees-plans">
            <thead>
              <tr>
                <th scope="col">{t.plan}</th>
                {plans.map((plan) => (
                  <th scope="col" key={plan.code}>
                    {planName(plan, locale)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map(([label, value]) => (
                <tr key={label}>
                  <th scope="row">{label}</th>
                  {plans.map((plan) => (
                    <td key={plan.code}>{value(plan)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {plans
          .filter((plan) => plan.trial_days)
          .map((plan) => (
            <p className={s.body} key={plan.code}>
              {planName(plan, locale)}: {fillCopy(t.trial, { n: n(plan.trial_days) })}
            </p>
          ))}
        {next && later('free') !== undefined && later('starter') !== undefined && later('pro') !== undefined ? (
          <p className={s.body} data-testid="fees-next">
            {fillCopy(t.next, {
              date: new Date(next.effective_from).toLocaleDateString(locale === 'bn' ? 'bn-BD' : 'en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'Asia/Dhaka' }),
              free: percent(later('free')!, locale),
              growth: percent(later('starter')!, locale),
              pro: percent(later('pro')!, locale),
            })}
          </p>
        ) : null}
        <h3 className={s.h3}>{t.calcTitle}</h3>
        <p className={s.body}>{t.calcLead}</p>
        <PlanCalc plans={pricing.plans} locale={locale} startPaisa={CALC_DEFAULT_PAISA} note={plansCopy[locale].calcSample} ui={{ label: s.planCalcLabel!, input: s.planCalcInput!, best: s.chip ?? s.eyebrow! }} />
      </div>
    </section>
  );
}

/** The packs on sale, and the order credit is used in. */
function Credits({ locale, config }: { locale: SiteLocale; config: SiteConfig }) {
  const t = siteCopy[locale].feesPage.credits;
  const packs = config.pricing?.packs ?? [];
  if (!config.pricing?.benefits.metered || packs.length === 0) return null;
  return (
    <section className={s.section} aria-labelledby="credits-title" id="credits">
      <div className={s.wrap}>
        <SectionHead eyebrow={t.eyebrow} title={t.title} id="credits-title" />
        <p className={s.body}>{t.lead}</p>
        <div style={{ overflowX: 'auto' }}>
          <table className={s.table} data-testid="fees-packs">
            <thead>
              <tr>
                <th scope="col">{t.pack}</th>
                <th scope="col">{t.units}</th>
                <th scope="col">{t.price}</th>
              </tr>
            </thead>
            <tbody>
              {packs.map((pack) => (
                <tr key={pack.code}>
                  <td>{locale === 'bn' ? pack.name_bn : pack.name_en}</td>
                  <td>{number(pack.units, locale)}</td>
                  <td>{money(pack.price_paisa, locale)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}

export function feesFaq(locale: SiteLocale, config: SiteConfig): FaqItem[] {
  const t = siteCopy[locale].feesPage.faq;
  return [
    t.start,
    ...(config.pricing?.creator_fee_bps === 0 ? [payoutAnswer(t.creators.q, t.creators.a, siteCopy[locale].payout.feesFaq, config, locale)] : []),
    t.returns,
    t.vat,
    t.courier,
  ];
}

export async function FeesPage({ locale }: { locale: SiteLocale }) {
  await perRequest();
  const config = await getSiteConfig();
  const t = siteCopy[locale].feesPage;
  return (
    <SiteShell locale={locale} config={config} path="/fees">
      <PageHead eyebrow={t.eyebrow} title={t.title} lead={t.lead} />
      <FeeTable locale={locale} config={config} variant="full" />
      {config.pricing ? (
        <section className={`${s.section} ${s.toneDark}`} aria-labelledby="fee-calc-title" id="calculator">
          <div className={`${s.wrap} ${s.calcGrid}`}>
            <div>
              <p className={s.eyebrow}>{t.calc.eyebrow}</p>
              <h2 className={s.h2} id="fee-calc-title">
                {t.calc.title}
              </h2>
              <p className={s.lead}>{t.calc.lead}</p>
            </div>
            <FeeCalc locale={locale} initialBps={config.pricing.seller_fee_bps} t={t.calc} />
          </div>
        </section>
      ) : null}
      <Plans locale={locale} config={config} />
      <Explainer locale={locale} config={config} />
      <Benefits locale={locale} config={config} />
      <Credits locale={locale} config={config} />
      <FAQ
        locale={locale}
        items={feesFaq(locale, config)}
        eyebrow={t.faqEyebrow}
        title={t.faqTitle}
        id="fees-faq"
        tone="band"
      />
    </SiteShell>
  );
}
