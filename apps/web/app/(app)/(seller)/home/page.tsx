'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useRef, useState } from 'react';

import { Icon } from '@/components/icons';
import { AccessStatus, GatedAction } from '@/components/network/Access';
import { VerificationCard } from '@/components/network/Verification';
import { FoundingRail } from '@/components/network/CreatorCards';
import { SellerFeedTop } from '@/components/market/SellerFeed';
import { CreatorTeam, DealActivity, FeaturedCreators, ProfileAndEarly, NeedsToday, OverviewCard, useOverview } from '@/components/network/SellerHomeBlocks';
import { WorkstationStrip } from '@/components/network/WorkstationStrip';
import { PageHeader } from '@/components/shell';
import { Card, Chip, ErrorState, LoadingBlock, PageSkeleton } from '@/components/ui';
import type { Access } from '@/lib/access';
import { showPlanUi } from '@/lib/access';
import { api } from '@/lib/api';
import type { CourierAccount } from '@/lib/couriers';
import type { HireView } from '@/lib/hire-work';
import type { ListingView } from '@/lib/market';
import type { ContractView } from '@/lib/market-deals';
import type { MoneySummary } from '@/lib/market-money';
import { shownShop, workspaceKind } from '@/lib/me';
import { formatPaisa } from '@/lib/money';
import { percent } from '@/lib/network';
import { featureOpen, featureState, gateOfState } from '@/lib/features';
import {
  accessFeature,
  creatorResults,
  dealFeeSaving,
  hasResults,
  setupSteps,
  type StepKey,
} from '@/lib/seller-home';
import { greetingKey } from '@/lib/seller-overview';
import { useSession } from '@/lib/session';
import { parseSiteConfig } from '@/lib/site-config';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

const STEP_LABELS: Record<StepKey, { title: 'home.step.courier' | 'home.step.deal' | 'home.step.creator'; hint: 'home.step.courierHint' | 'home.step.dealHint' | 'home.step.creatorHint' }> = {
  courier: { title: 'home.step.courier', hint: 'home.step.courierHint' },
  deal: { title: 'home.step.deal', hint: 'home.step.dealHint' },
  creator: { title: 'home.step.creator', hint: 'home.step.creatorHint' },
};

/**
 * WP-S5: Seller Home, the first screen of a shop that started from the public
 * site with the creator network alone: a setup checklist, what creators have
 * done for the shop, and the business dashboard one free, reversible click
 * away. A Studio is sent to its own home; a FULL shop may open it too.
 *
 * WP "Two personas" (B3), R2 R3: the verification card while the shop is
 * not approved, and the creators to look at (browsing needs no approval).
 */
/** U3/R3: why a deal step is not open yet, from the one feature state (no "ask for access"). */
function earlyHintKey(state: ReturnType<typeof featureState>): 'home.earlyHint' | 'home.earlyStaged' | 'home.earlyReview' {
  if (state === 'EARLY_ACCESS' || state === 'COMING_SOON') return 'home.earlyStaged';
  if (state === 'PENDING') return 'home.earlyReview';
  return 'home.earlyHint';
}

export default function SellerHomePage() {
  const { t, locale } = useSession();
  const { me, current, can, permissions } = useShop();
  const router = useRouter();
  const creator = workspaceKind(current ?? undefined) === 'CREATOR';
  useEffect(() => {
    if (creator) router.replace('/studio');
  }, [creator, router]);

  const known = permissions !== null && !creator;
  // D7: each capability from its one honest state.
  const market = featureOpen(me, 'deals');
  const hire = featureOpen(me, 'direct_hire') || featureOpen(me, 'campaigns');
  const marketView = known && market && can('market.view');

  const accounts = useApi<CourierAccount[]>(known ? '/couriers/accounts' : null);
  const listings = useApi<{ items: ListingView[] }>(marketView ? '/market/listings' : null);
  const contracts = useApi<{ items: ContractView[] }>(marketView ? '/market/contracts' : null);
  const hires = useApi<{ items: HireView[] }>(marketView && hire ? '/hires' : null);
  const money = useApi<MoneySummary>(marketView && can('money.view') ? '/market/money/summary' : null);
  const requests = useApi<{ items: { feature: string }[] }>(known ? '/early-access' : null);
  const access = useApi<Access>(known ? '/billing/entitlements' : null);
  const site = useApi<unknown>(known && market ? '/public/site-config' : null);
  const gate = gateOfState(featureState(me, 'deals'));
  const [days, setDays] = useState<7 | 30>(7);
  const overview = useOverview(marketView, days);
  const week = useOverview(marketView && days !== 7, 7);
  const shopName = shownShop(me)?.name ?? '';

  // The site's "Request access" link lands here with `?access=<feature>`.
  const [noted, setNoted] = useState(false);
  const [requestError, setRequestError] = useState<unknown>(null);
  const handled = useRef(false);
  const reloadRequests = requests.reload;
  useEffect(() => {
    if (!known || handled.current) return;
    handled.current = true;
    const feature = accessFeature(window.location.search);
    if (!feature) return;
    void api
      .post('/early-access', { feature })
      .then(() => {
        setNoted(true);
        reloadRequests();
      })
      .catch(setRequestError)
      .finally(() => router.replace('/home'));
  }, [known, reloadRequests, router]);

  const steps = setupSteps({
    couriers: accounts.data?.length ?? 0,
    market,
    listings: listings.data?.items.length ?? 0,
    contracts: contracts.data?.items.length ?? 0,
    hires: hires.data?.items.length ?? 0,
  });
  const done = steps.filter((step) => step.state === 'done').length;
  // S3: a count is shown only once everything it counts has answered (no "0 of 3" that flips).
  const answered = (call: { data: unknown; error: unknown }, used: boolean) => !used || call.data !== null || call.error !== null;
  const setupReady =
    answered(accounts, known) && answered(listings, marketView) && answered(contracts, marketView) && answered(hires, marketView && hire);
  const resultsReady = answered(money, marketView && can('money.view')) && answered(contracts, marketView) && answered(hires, marketView && hire);
  const results = creatorResults(money.data?.statements, contracts.data?.items ?? [], hires.data?.items.length ?? 0);
  const fees = site.data ? parseSiteConfig(site.data).fees : null;
  const saving = dealFeeSaving(fees, access.data?.plan, showPlanUi(access.data ?? null));

  if (creator) {
    return null;
  }
  if (!known) {
    // P4: a skeleton, not an empty page, until /me answers.
    return <PageSkeleton />;
  }
  const weekly = days === 7 ? overview.data : week.data;
  const summary = !marketView
    ? t('home.subtitle')
    : weekly && weekly.current.orders
      ? t('sh.summary', { n: String(weekly.current.orders), m: String(weekly.current.delivered) })
      : t('sh.summaryNone');

  return (
    <>
      <PageHeader
        title={shopName ? t(greetingKey(new Date()), { shop: shopName }) : t('home.title')}
        subtitle={summary}
        actions={
          marketView ? (
            <>
              <Link href="/creators/deals/new" className="btn">
                {t('sh.postDeal')}
              </Link>
              <Link href="/creators/explore" className="btn btn--primary">
                {t('sh.inviteCreators')}
              </Link>
            </>
          ) : undefined
        }
      />
      <div className="content stack">
        {noted ? (
          <div className="notice notice--good" role="status">
            {t('home.accessNoted')}
          </div>
        ) : null}
        {requestError ? <ErrorState error={requestError} /> : null}
        {/* R2 R3: the verification card until the account is verified. */}
        {known ? <VerificationCard hideWhenVerified /> : null}
        {known && gate === 'closed' ? <AccessStatus gate={gate} /> : null}
        <WorkstationStrip />

        {marketView ? (
          <div className="grid2">
            <OverviewCard days={days} onDays={setDays} overview={overview} />
            <NeedsToday money={money.data ?? undefined} />
          </div>
        ) : null}
        {marketView ? <FeaturedCreators listings={listings.data?.items ?? []} shop={shopName} /> : null}
        {marketView ? (
          <div className="grid2">
            <SellerFeedTop />
            <CreatorTeam overview={overview.data ?? undefined} failed={Boolean(overview.error)} />
          </div>
        ) : null}
        {marketView ? (
          <div className="grid2">
            <DealActivity />
            <ProfileAndEarly />
          </div>
        ) : null}

        <div className="grid2">
          <Card title={t('home.setupTitle')} hint={setupReady ? t('home.setupDone', { done, total: steps.length }) : undefined}>
            {setupReady ? null : <LoadingBlock rows={3} columns={2} />}
            <ul className="linklist" data-testid="home-setup" hidden={!setupReady}>
              {steps.map((step) => {
                const label = STEP_LABELS[step.key];
                return (
                  <li key={step.key} className="homestep">
                    <span className={`homestep__mark homestep__mark--${step.state}`} aria-hidden="true">
                      {step.state === 'done' ? <Icon name="check" size={14} /> : null}
                    </span>
                    <span className="homestep__text">
                      <strong>{t(label.title)}</strong>
                      <span className="table__sub">
                        {/* The verification hint once (on the deal step), not under every row. */}
                        {step.state === 'early' && step.key === 'deal' ? t(earlyHintKey(featureState(me, 'deals'))) : t(label.hint)}
                      </span>
                    </span>
                    {step.state === 'done' ? (
                      <Chip label={t('home.step.done')} tone="good" />
                    ) : step.state === 'early' ? (
                      step.key === 'deal' ? (
                        <GatedAction feature="deals" label={t('home.step.open')} href={step.href} />
                      ) : (
                        <Link href="/creators/explore" className="btn btn--sm">
                          {t('net.exploreCta')}
                        </Link>
                      )
                    ) : (
                      <Link href={step.href} className="btn btn--sm">
                        {t('home.step.open')}
                      </Link>
                    )}
                  </li>
                );
              })}
            </ul>
          </Card>

          <Card title={t('home.resultsTitle')}>
            {!resultsReady ? (
              <LoadingBlock rows={2} columns={4} />
            ) : hasResults(results) ? (
              <div className="minitiles" data-testid="home-results">
                <Mini label={t('home.results.creators')} value={String(results.creators)} />
                <Mini label={t('home.results.payable')} value={formatPaisa(results.payablePaisa, { locale })} />
                <Mini label={t('home.results.paid')} value={formatPaisa(results.paidPaisa, { locale })} />
                {hire ? <Mini label={t('home.results.hires')} value={String(results.hires)} /> : null}
              </div>
            ) : (
              <p className="card__hint">{t('home.results.empty')}</p>
            )}
          </Card>
        </div>

        <FoundingRail />

        {saving ? (
          <Card
            title={t('home.upsellTitle')}
            actions={
              <Link href="/plans" className="btn btn--sm">
                {t('home.upsellCta')}
              </Link>
            }
          >
            <p className="card__hint" data-testid="home-upsell">
              {t('home.upsell', { from: percent(saving.fromBps, locale), to: percent(saving.toBps, locale) })}
            </p>
          </Card>
        ) : null}

      </div>
    </>
  );
}

function Mini({ label, value }: { label: string; value: string }) {
  return (
    <div className="mini">
      <span className="tile__label">{label}</span>
      <span className="mini__value">{value}</span>
    </div>
  );
}
