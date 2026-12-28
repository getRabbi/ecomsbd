'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react';

import { Icon } from '@/components/icons';
import { AccessStatus, GatedAction } from '@/components/network/Access';
import { VerificationCard } from '@/components/network/Verification';
import { FoundingRail } from '@/components/network/CreatorCards';
import { useCreatorActions } from '@/components/market-v2/actions';
import { BudgetFinder } from '@/components/market-v2/BudgetFinder';
import { MatchDeck } from '@/components/market-v2/MatchDeck';
import {
  BroughtYou, CreatorsForYou, FirstNeed, KnowCreator, MoreCreators, openNeeds, ShopToday, WorkstationToday, YourListings,
} from '@/components/market-v2/SellerHome';
import { SellerToday } from '@/components/market-v2/SellerToday';
import { SoldVideos } from '@/components/market-v2/SoldVideos';
import { CreatorTeam, DealActivity, ProfileAndEarly, useOverview } from '@/components/network/SellerHomeBlocks';
import { WhenNear } from '@/components/WhenNear';
import { PageHeader } from '@/components/shell';
import { Card, Chip, ErrorState, LoadingBlock, PageSkeleton } from '@/components/ui';
import { FeeChangeBanner } from '@/components/fees/FeeChangeBanner';
import { OfferBanner } from '@/components/fees/OfferBanner';
import { api } from '@/lib/api';
import type { CourierAccount } from '@/lib/couriers';
import type { ListingView } from '@/lib/market';
import type { MoneySummary } from '@/lib/market-money';
import type { TodayAnswer } from '@/lib/market-v2';
import { shownShop, workspaceKind } from '@/lib/me';
import { formatPaisa } from '@/lib/money';
import { featureOpen, featureState, gateOfState } from '@/lib/features';
import {
  accessFeature,
  creatorResults,
  hasResults,
  setupSteps,
  type StepKey,
} from '@/lib/seller-home';
import { useMediaQuery } from '@/lib/prefs';
import { feedPath, type SellerFeedPage } from '@/lib/seller-feed';
import { greetingKey, type HomeCounts } from '@/lib/seller-overview';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { type AsyncState, SHOWN, useApi } from '@/lib/useApi';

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

const answered = (call: { data: unknown; error: unknown }, used: boolean) => !used || call.data !== null || call.error !== null;

export default function SellerHomePage() {
  const { t } = useSession();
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
  // Looking around needs no verification (`seller_browse`), and `/me` hides market.view until then.
  const browse = known && (can('market.view') || can('hire.manage') || featureOpen(me, 'explore'));

  // Q-8: the first screen's reads are sent first; the cards below read when they come near.
  const [lower, setLower] = useState(false);
  const [composing, setComposing] = useState(false);
  const counts = useApi<HomeCounts>(marketView ? '/market/seller/counts' : null);
  const today = useApi<TodayAnswer>(known && browse ? '/market/today' : null);
  const feed = useApi<SellerFeedPage>(marketView ? feedPath('home') : null);
  // Only a shop with a deal or a hire can have a review to write, so nobody else asks.
  const toReview = useApi<{ pending: number }>(counts.data?.contracts || counts.data?.hires ? '/market/reviews/count' : null);
  const money = useApi<MoneySummary>(marketView && lower && can('money.view') ? '/market/money/summary' : null);
  const listings = useApi<{ items: ListingView[] }>(marketView && (lower || composing) ? '/market/listings' : null);
  const overview = useOverview(marketView && lower);
  const actions = useCreatorActions();
  const phone = useMediaQuery('(max-width: 899px)');
  const gate = gateOfState(featureState(me, 'deals'));
  const shopName = shownShop(me)?.name ?? '';

  // The site's "Request access" link lands here with `?access=<feature>`.
  const [noted, setNoted] = useState(false);
  const [requestError, setRequestError] = useState<unknown>(null);
  const handled = useRef(false);
  useEffect(() => {
    if (!known || handled.current) return;
    handled.current = true;
    const feature = accessFeature(window.location.search);
    if (!feature) return;
    void api
      .post('/early-access', { feature })
      .then(() => setNoted(true))
      .catch(setRequestError)
      .finally(() => router.replace('/home'));
  }, [known, router]);

  if (creator) {
    return null;
  }
  if (!known) {
    // P4: a skeleton, not an empty page, until /me answers.
    return <PageSkeleton />;
  }
  const n = counts.data;
  const needs = openNeeds(n, money.data, toReview.data?.pending);
  const waiting = openNeeds(n, null, undefined)[0];
  // A shop that has not worked with anybody yet: its setup steps first, and no row of zeros.
  const fresh = !marketView || (n !== null && !n.contracts && !n.hires && n.listings === 0);
  const summary = waiting ? (
    <FirstNeed need={waiting} />
  ) : fresh || !n ? (
    t('home.subtitle')
  ) : (
    t('sh.caughtUpHint')
  );
  const matches = today.data?.matches ?? null;
  const shown = [
    ...(feed.data?.items ?? []).map((item) => item.creator?.handle),
    ...(matches?.items ?? []).map((item) => item.creator.handle),
  ].filter((handle): handle is string => Boolean(handle));

  const near = (block: ReactNode) => (
    <WhenNear onShow={setLower} fallback={<Waiting />}>
      {block}
    </WhenNear>
  );
  const blocks = {
    creators: browse ? <CreatorsForYou feed={marketView ? feed : null} matches={matches} actions={actions} /> : null,
    matches: matches?.items.length ? <MatchDeck key={matches.next_at} matches={matches} actions={actions} /> : null,
    budget: browse ? (
      <WhenNear margin="0px" fallback={<Waiting />}>
        <BudgetFinder />
      </WhenNear>
    ) : null,
    sold: today.data?.sold?.length ? <SoldVideos items={today.data.sold} /> : null,
    shop: marketView && !fresh ? near(<ShopToday counts={counts} needs={needs} />) : null,
    brought: marketView && !fresh ? near(<BroughtYou overview={overview} actions={actions} />) : null,
    listings: marketView && !fresh ? near(<YourListings listings={listings} />) : null,
    // `/analytics/today` needs the money permission.
    workstation: known && me?.workstation_used === true && can('money.view') ? near(<WorkstationToday />) : null,
    // Without a matched feed the three above are the search's first three.
    more: browse ? near(<MoreCreators shown={shown} actions={actions} skip={feed.data?.items.length ? 0 : 3} />) : null,
    know: marketView ? <KnowCreator /> : null,
  };
  const rows: (keyof typeof blocks | (keyof typeof blocks)[])[] = phone
    ? ['matches', 'shop', 'creators', 'brought', 'sold', 'budget', 'listings', 'more', 'workstation', 'know']
    : ['creators', ['matches', 'budget'], 'sold', ['shop', 'brought'], ['listings', 'workstation'], 'more', 'know'];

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
        <div className="mv-page">
          {noted ? (
            <div className="notice notice--good" role="status">
              {t('home.accessNoted')}
            </div>
          ) : null}
          {requestError ? <ErrorState error={requestError} /> : null}
          {/* R2 R3: the verification card until the account is verified. */}
          {known ? <VerificationCard hideWhenVerified /> : null}
          {known && gate === 'closed' ? <AccessStatus gate={gate} /> : null}
          {fresh ? <SetupSteps marketView={marketView} market={market} hire={hire} counts={counts} listings={listings} /> : null}
          <SellerToday today={today} title={t('mv.today')} actions={actions} listings={listings.data?.items ?? null} onAttachNeeded={() => setComposing(true)} />
          {rows.map((row) =>
            typeof row === 'string' ? (
              <Fragment key={row}>{blocks[row]}</Fragment>
            ) : (
              <div key={row.join()} className="mv-pair">
                {row.map((id) => (
                  <Fragment key={id}>{blocks[id]}</Fragment>
                ))}
              </div>
            ),
          )}
          {/* What the design does not show keeps its place at the end; nothing is lost. */}
          {marketView ? (
            <WhenNear onShow={setLower} fallback={<Waiting />}>
              <div className="grid2">
                {fresh ? null : <CreatorTeam overview={overview.data ?? undefined} failed={Boolean(overview.error)} />}
                {fresh ? null : <DealActivity />}
                <ProfileAndEarly />
              </div>
            </WhenNear>
          ) : null}
          <WhenNear onShow={setLower} fallback={<Waiting />}>
            <OfferBanner when={marketView} />
            <FeeChangeBanner />
            {fresh ? null : (
              <div className="grid2">
                <SetupSteps marketView={marketView} market={market} hire={hire} counts={counts} listings={listings} />
                <Results marketView={marketView} hire={hire} counts={counts} money={money} />
              </div>
            )}
          </WhenNear>
          <FoundingRail showInvite={!marketView} />
        </div>
        {actions.dialog}
      </div>
    </>
  );
}

/** A block on its way, about as tall as the real one, so the rows below stay below. */
function Waiting() {
  return (
    <section className="mv-panel mv-wait">
      <LoadingBlock rows={3} columns={2} />
    </section>
  );
}

/** The setup checklist: right under the greeting for a new shop, else one of the last cards. */
function SetupSteps({
  marketView,
  market,
  hire,
  counts,
  listings,
}: {
  marketView: boolean;
  market: boolean;
  hire: boolean;
  counts: AsyncState<HomeCounts>;
  listings: AsyncState<{ items: ListingView[] }>;
}) {
  const { t } = useSession();
  const { me } = useShop();
  // Before creator deals are open to the shop there is only the courier to count.
  const accounts = useApi<CourierAccount[]>(marketView ? null : '/couriers/accounts', undefined, SHOWN);
  const hires = hire ? (counts.data?.hires ?? 0) : 0;
  const steps = setupSteps({
    couriers: counts.data?.couriers ?? accounts.data?.length ?? 0,
    market,
    listings: counts.data?.listings ?? listings.data?.items.length ?? 0,
    contracts: counts.data?.contracts ?? 0,
    hires,
  });
  const done = steps.filter((step) => step.state === 'done').length;
  // S3: a count is shown only once everything it counts has answered (no "0 of 3" that flips).
  // An older API leaves the listings out of its counts: then they are counted from the list.
  const listed = counts.data?.listings !== undefined || answered(listings, marketView);
  const setupReady = answered(accounts, !marketView) && listed && answered(counts, marketView);

  return (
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
  );
}

/** What creators have done for the shop: who works with it, what it owes and has paid. */
function Results({ marketView, hire, counts, money }: { marketView: boolean; hire: boolean; counts: AsyncState<HomeCounts>; money: AsyncState<MoneySummary> }) {
  const { t, locale } = useSession();
  const { can } = useShop();
  const resultsReady = answered(money, marketView && can('money.view')) && answered(counts, marketView);
  const results = creatorResults(money.data?.statements, counts.data?.creators ?? 0, hire ? (counts.data?.hires ?? 0) : 0);
  return (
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
