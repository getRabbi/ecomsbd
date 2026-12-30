'use client';

import { BalanceCard } from '@/components/fees/BalanceCard';
import { CodeField } from '@/components/fees/CodeField';
import { CreditBars } from '@/components/fees/CreditBars';
import { EpsStrip } from '@/components/fees/EpsStrip';
import { FeeChangeBanner } from '@/components/fees/FeeChangeBanner';
import { OnlineHistory } from '@/components/fees/OnlineHistory';
import { PackShop } from '@/components/fees/PackShop';
import { PhoneUnlock } from '@/components/fees/PhoneUnlock';
import { PlansCard } from '@/components/fees/PlansCard';
import { Referral } from '@/components/Referral';
import { PageHeader } from '@/components/shell';
import { Card, ErrorState, LoadingBlock } from '@/components/ui';
import { workspaceKind } from '@/lib/me';
import {
  count,
  feesCopy,
  fillFee,
  localDigits,
  offerName,
  offerRule,
  pct,
  taka,
  type Credit,
  type FeesCopy,
  type MyOffers,
  type Packs,
} from '@/lib/fees';
import { formatDate } from '@/lib/money';
import { onlineCopy } from '@/lib/online-pay';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { balanceShown, renewsByItself, type ShopBalance } from '@/lib/shop-balance';
import { parseSiteConfig, type SitePricing } from '@/lib/site-config';
import { useApi } from '@/lib/useApi';

/** Days before a change that costs more may start (the Pricing Book's notice rule). */
const NOTICE_DAYS = 7;

/** Fees program P6 and plans (Q3): what is free, plans, SMS and calls left, packs, offers and codes. */
export default function WorkstationPage() {
  const { locale } = useSession();
  const { can, current, permissions } = useShop();
  const c = feesCopy[locale];
  const creator = workspaceKind(current ?? undefined) === 'CREATOR';
  const owner = can('billing.manage');
  const site = useApi<unknown>('/public/site-config');
  const credit = useApi<Packs>(!creator && permissions && owner ? '/billing/packs' : null);
  const balance = useApi<ShopBalance>(!creator && permissions && owner ? '/billing/balance' : null);
  const offers = useApi<MyOffers>(!creator && permissions ? '/promotions/mine' : null);
  const pricing = site.data ? parseSiteConfig(site.data).pricing : null;
  const payout = pricing?.payout_fee_bps ? pct(pricing.payout_fee_bps, locale) : null;

  if (creator) {
    return (
      <>
        <PageHeader title={c.title} />
        <div className="content">
          <Card>
            <p>{payout ? fillFee(c.creatorPagePayout, { payout }) : c.creatorPage}</p>
          </Card>
        </div>
      </>
    );
  }
  return (
    <>
      <PageHeader title={c.title} subtitle={c.subtitle} />
      <div className="content">
        <FeeChangeBanner />
        <Card title={c.included}>
          <ul className="grid2" style={{ margin: 0, paddingInlineStart: 18, gap: '4px 24px' }}>
            {c.includedList.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
          {pricing ? <p className="card__hint" style={{ marginTop: 12 }}>{fillFee(payout ? c.feeLinePayout : c.feeLine, { rate: pct(pricing.seller_fee_bps, locale), payout: payout ?? '' })}</p> : null}
        </Card>

        {owner ? (
          <PlansCard
            renews={renewsByItself(balance.data)}
            onChanged={() => {
              credit.reload();
              balance.reload();
            }}
          />
        ) : null}
        {balance.error ? <ErrorState error={balance.error} onRetry={balance.reload} /> : null}
        {balanceShown(balance.data) ? <BalanceCard view={balance.data} onChanged={balance.reload} /> : null}

        {owner ? (
          <Card title={c.creditTitle}>
            <CreditBars />
            {credit.error ? <ErrorState error={credit.error} onRetry={credit.reload} /> : null}
            {!credit.data && !credit.error ? <LoadingBlock rows={2} columns={2} /> : null}
            {credit.data ? <CreditNow credit={credit.data.credit} pricing={pricing} c={c} /> : null}
          </Card>
        ) : null}

        <Card title={c.offersTitle}>
          {offers.error ? <ErrorState error={offers.error} onRetry={offers.reload} /> : null}
          {offers.data ? <Offers mine={offers.data} onChanged={offers.reload} c={c} /> : null}
          {owner ? (
            <>
              <p className="card__hint">{c.codeCredit}</p>
              <CodeField
                context={{ place: 'WORKSTATION' }}
                onUsed={() => {
                  credit.reload();
                  offers.reload();
                }}
              />
            </>
          ) : permissions ? (
            <p className="card__hint">{c.ownerOnly}</p>
          ) : null}
        </Card>

        {owner && credit.data ? (
          <div id="top-up">
            <PackShop data={credit.data} onChanged={credit.reload} />
          </div>
        ) : null}
        {owner ? <OnlineHistory /> : null}
        {owner && credit.data?.online?.available ? <EpsStrip label={onlineCopy[locale].strip} className="onlinepay__strip" /> : null}
        {/* Renders nothing unless the server offers it. */}
        <Referral />
      </div>
    </>
  );
}

function CreditNow({ credit, pricing, c }: { credit: Credit[]; pricing: SitePricing | null; c: FeesCopy }) {
  const { locale } = useSession();
  const n = (value: number) => count(value, locale);
  const metered = credit.some((row) => row.metered);
  return (
    <>
      <div className="statgrid" data-testid="credit">
        {credit.map((row) => (
          <div className="stat" key={row.kind} style={{ alignContent: 'start' }}>
            <span className="card__hint">{row.kind === 'SMS' ? c.sms : c.calls}</span>
            <span>
              <span className="stat__value">{n(row.used)}</span> {c.used}
            </span>
            {row.metered && row.included !== null ? (
              <>
                <span className="meter" aria-hidden="true">
                  <span className="meter__fill" style={{ width: `${Math.min(100, (100 * row.used) / Math.max(1, row.included))}%` }} />
                </span>
                <span className="card__hint">{fillFee(c.leftOf, { left: n(row.remaining ?? 0), all: n(row.included) })}</span>
              </>
            ) : null}
            {row.extra_remaining > 0 ? <strong>{fillFee(c.extra, { n: n(row.extra_remaining) })}</strong> : null}
            {row.packs.map((pack, index) => (
              <span className="card__hint" key={index}>
                {c.source[pack.source] ?? ''}: {fillFee(c.expires, { left: n(pack.remaining), all: n(pack.units), date: formatDate(pack.expires_at, { locale }) })}
              </span>
            ))}
          </div>
        ))}
      </div>
      {metered ? null : <p>{c.freeNow}</p>}
      {pricing && !metered ? (
        <p className="card__hint">
          {fillFee(c.later, { days: n(NOTICE_DAYS), sms: n(pricing.benefits.sms_segments), calls: n(pricing.benefits.auto_calls) })}
        </p>
      ) : null}
      {pricing && metered ? (
        <>
          <h3 className="card__title" style={{ marginTop: 14 }}>{c.bonusTitle}</h3>
          <p className="card__hint">
            {fillFee(c.bonus, {
              amount: taka(100_000, locale),
              sms: n(pricing.ad_bonus.sms_per_1000),
              calls: n(pricing.ad_bonus.calls_per_1000),
              smsCap: n(pricing.ad_bonus.sms_cap),
              callsCap: n(pricing.ad_bonus.calls_cap),
            })}
          </p>
        </>
      ) : null}
    </>
  );
}

function Offers({ mine, onChanged, c }: { mine: MyOffers; onChanged: () => void; c: FeesCopy }) {
  const { locale } = useSession();
  const locked = mine.items.find((item) => item.needs_phone);
  return (
    <div data-testid="my-offers">
      {mine.items.length === 0 ? <p className="card__hint">{c.offersNone}</p> : null}
      {mine.items.map((offer, index) => (
        <div key={`${offer.id}-${index}`} style={{ padding: '8px 0', borderBottom: '1px solid var(--stroke)' }}>
          <strong>{offerName(offer, locale)}</strong>
          <p style={{ margin: '2px 0' }}>{offerRule(offer, locale)}</p>
          <span className="card__hint">
            {[
              fillFee(c.usesLeft, { n: count(offer.uses_left, locale) }),
              offer.left_paisa === null ? null : fillFee(c.leftToSave, { amount: taka(offer.left_paisa, locale) }),
              fillFee(c.until, { date: formatDate(offer.ends_at, { locale }) }),
            ]
              .filter(Boolean)
              .join(' · ')}
          </span>
        </div>
      ))}
      {locked ? <PhoneUnlock offer={locked} onDone={onChanged} /> : null}
      {mine.phone.verified && mine.phone.last2 ? <p className="card__hint">{fillFee(c.phoneDone, { last2: localDigits(mine.phone.last2, locale) })}</p> : null}
      {mine.saved_paisa > 0 ? <p>{fillFee(c.savedSoFar, { amount: taka(mine.saved_paisa, locale) })}</p> : null}
    </div>
  );
}
