'use client';

// This screen's strings load with it.
import '@/lib/network-screen-register';
import Link from 'next/link';
import { Fragment, useState, type FormEvent, type ReactNode } from 'react';

import { StrengthMeter, useNetworkAccess } from '@/components/network/Access';
import { VerificationCard } from '@/components/network/Verification';
import { StudioOnboarding } from '@/components/market/StudioOnboarding';
import { DealsForYou, type DealFeed } from '@/components/market-v2/DealCards';
import { DealDeck } from '@/components/market-v2/DealDeck';
import { LevelPanel, MoneyPanel, PhotoCard, ProfileViews, ShareAndEarn, WaitingForYou } from '@/components/market-v2/StudioHome';
import { StudioToday } from '@/components/market-v2/StudioToday';
import { PaidBriefsCard, StudioActivity } from '@/components/network/StudioHomeBlocks';
import { WhenNear } from '@/components/WhenNear';
import { PageHeader } from '@/components/shell';
import { Card, EmptyState, ErrorState, LoadingBlock, PageSkeleton } from '@/components/ui';
import { api } from '@/lib/api';
import type { OpportunityView } from '@/lib/hire-work';
import type { CreatorProfileView } from '@/lib/market';
import { forgetRef, rememberRef } from '@/lib/market-growth';
import { firstName, hasPublicPage, type DealMatches, type TodayAnswer } from '@/lib/market-v2';
import { shownShop, workspaceKind } from '@/lib/me';
import { SITE } from '@/lib/network';
import { creatorActs, forgetInvite, rememberInvite } from '@/lib/personas';
import { useMediaQuery } from '@/lib/prefs';
import { greetingKey } from '@/lib/seller-overview';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import type { CreatorCounts } from '@/lib/studio-home';
import { featureOpen } from '@/lib/features';
import { SHOWN, useApi } from '@/lib/useApi';

/**
 * The creator Studio's home (V5 §5.3).
 *
 * * From a shop (or no workspace): open the creator workspace this person
 *   already owns, or create one while sign-up is open (`POST /v1/creators`).
 * * In a creator workspace: onboarding until the profile is complete, then
 *   the discovery feed (For you, Trending, New, Following, search; M5.8).
 *
 * WP "Two personas" (B3): this is the Creator Studio's Home. While support reviews the
 * Studio, the approval checklist. Sign-up always makes a Studio (status REQUESTED until
 * support approves it); a shop's invite link (`?invite=`) is kept across sign-in and sent
 * with it.
 *
 * Marketplace V2: Today, the money and what waits, the deals that fit, the five of the day,
 * sharing, the level and who looked; then what was here before.
 */
export default function StudioPage() {
  const { t } = useSession();
  const { me, current, switchShop } = useShop();
  const creator = workspaceKind(current ?? undefined) === 'CREATOR';

  // P4: until /me says which workspace this is, a skeleton (not the
  // "become a creator" header flashing first).
  if (!me) return <PageSkeleton />;
  if (creator) return <CreatorHome />;
  return (
    <>
      <PageHeader title={t('mkt.studioTitle')} subtitle={t('mkt.studioSubtitle')} />
      <div className="content">
        <BecomeCreator me={me} onSwitch={(id) => switchShop(id, '/studio')} />
      </div>
    </>
  );
}

/** Puts a block's reads off until it is near the screen (D13). */
const near = (block: ReactNode) => <WhenNear fallback={<Waiting />}>{block}</WhenNear>;

function CreatorHome() {
  const { t } = useSession();
  const { me } = useShop();
  const profile = useApi<CreatorProfileView>('/market/creator/profile', undefined, SHOWN);
  const access = useNetworkAccess();
  const today = useApi<TodayAnswer<DealMatches>>('/market/today');
  const counts = useApi<CreatorCounts>('/market/creator/counts');
  // Only a creator with a deal or a hire can have a review to write, so nobody else asks.
  const toReview = useApi<{ pending: number }>(counts.data?.contracts || counts.data?.hires ? '/market/reviews/count' : null);
  const phone = useMediaQuery('(max-width: 899px)');
  const approved = creatorActs(me);
  const ready = profile.data?.next_step === 'DONE';
  const handle = profile.data?.handle;
  const name = firstName(shownShop(me)?.name ?? '');
  const orders = counts.data?.orders_week ?? 0;
  const matches = today.data?.matches;

  const blocks = {
    money: near(<MoneyPanel />),
    waiting: <WaitingForYou counts={counts} toReview={toReview.data?.pending} />,
    deals: ready ? near(<Deals />) : null,
    deck: matches?.items.length ? <DealDeck key={matches.next_at} matches={matches} /> : null,
    share: near(<ShareAndEarn />),
    level: near(<LevelPanel />),
    views: near(<ProfileViews />),
  };
  const show = (id: keyof typeof blocks) => <Fragment key={id}>{blocks[id]}</Fragment>;

  return (
    <>
      <PageHeader
        title={name ? t(greetingKey(new Date()), { shop: name }) : t('nav.home')}
        subtitle={orders ? t('mv.st.orders', { n: orders }) : t('net.home.subtitle')}
        actions={
          approved && handle && hasPublicPage(profile.data) ? (
            <a className="btn" href={`${SITE}/@${handle}`} target="_blank" rel="noopener noreferrer" data-testid="studio-as-shop">
              {t('mv.st.asShop')}
            </a>
          ) : undefined
        }
      />
      <div className="content stack">
        <div className="mv-page">
          <VerificationCard hideWhenVerified />
          {profile.error ? <ErrorState error={profile.error} onRetry={profile.reload} /> : null}
          {profile.data && !ready ? <StudioOnboarding key={profile.data.next_step} profile={profile.data} onChanged={profile.reload} /> : null}
          {approved && access.data?.strength?.missing.includes('photo') ? <PhotoCard onSaved={access.reload} /> : null}
          <StudioToday today={today} />
          {phone ? (
            (['money', 'waiting', 'deals', 'share', 'deck', 'level', 'views'] as const).map(show)
          ) : (
            <>
              <div className="mv-pair">
                {show('money')}
                {show('waiting')}
              </div>
              {show('deals')}
              <div className="mv-pair">
                {show('deck')}
                <div className="mv-stack">
                  {show('share')}
                  {show('level')}
                </div>
              </div>
              {show('views')}
            </>
          )}
          {/* What the design does not show keeps its place at the end; nothing is lost. */}
          {near(
            <>
              <div className="grid2">
                <StudioActivity />
                <StrengthMeter strength={access.data?.strength} />
              </div>
              <PaidBriefsCard />
              {featureOpen(me, 'campaigns') ? <MatchedBriefs /> : null}
            </>,
          )}
        </div>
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

function Deals() {
  return <DealsForYou feed={useApi<DealFeed>('/discovery/feed', { surface: 'for_you', platform: 'web' })} />;
}

/** Paid briefs that fit, once campaigns are open. */
function MatchedBriefs() {
  const { t } = useSession();
  const matches = useApi<{ items: OpportunityView[] }>('/opportunities');
  const top = (matches.data?.items ?? []).filter((item) => item.accepting && !item.answered).slice(0, 3);
  return (
    <Card
      title={t('net.home.matched')}
      actions={
        <Link href="/studio/opportunities" className="btn btn--sm">
          {t('net.home.allOpportunities')}
        </Link>
      }
    >
      {top.length ? (
        <ul className="linklist" data-testid="studio-matches">
          {top.map((item) => (
            <li key={item.id}>
              <Link href={`/studio/opportunities/${item.id}`}>{item.brief.title ?? item.id}</Link>
            </li>
          ))}
        </ul>
      ) : (
        <p className="card__hint">{t('net.home.noMatches')}</p>
      )}
    </Card>
  );
}

function BecomeCreator({
  me,
  onSwitch,
}: {
  me: NonNullable<ReturnType<typeof useShop>['me']>;
  onSwitch: (tenantId: string) => Promise<void>;
}) {
  const { t } = useSession();
  const [name, setName] = useState(me.display_name ?? '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  // WP-M6.3: a creator's invite link (`/earn?ref=` → `/studio?ref=`, kept across sign-in).
  const [ref] = useState(() => (typeof window === 'undefined' ? null : rememberRef(window.location.search, window.localStorage)));
  const [invite] = useState(() => (typeof window === 'undefined' ? null : rememberInvite(window.location.search, window.localStorage)));
  const owned = me.tenants.find((tenant) => tenant.kind === 'CREATOR');

  async function create(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const created = await api.post<{ tenant_id: string }>('/creators', {
        display_name: name,
        referrer_handle: ref,
        invite,
      });
      forgetRef(window.localStorage);
      forgetInvite(window.localStorage);
      await onSwitch(created.tenant_id);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  if (owned) {
    return (
      <Card title={t('mkt.studio.createTitle')}>
        <button type="button" className="btn btn--primary" onClick={() => void onSwitch(owned.id)}>
          {t('mkt.studio.switch')}
        </button>
      </Card>
    );
  }
  if (!me.market_creator_signup) {
    return (
      <Card>
        <EmptyState title={t('mkt.studio.createTitle')} hint={t('mkt.studio.closed')} />
      </Card>
    );
  }
  return (
    <Card title={t('mkt.studio.createTitle')} hint={t('mkt.studio.createBody')}>
      {error ? <ErrorState error={error} /> : null}
      <form onSubmit={(event) => void create(event)} style={{ display: 'grid', gap: 12, maxWidth: 420 }}>
        <label style={{ display: 'grid', gap: 6 }}>
          <span>{t('mkt.studio.createName')}</span>
          <input className="input" value={name} minLength={2} maxLength={80} required onChange={(e) => setName(e.target.value)} />
        </label>
        <div>
          <button className="btn btn--primary" type="submit" disabled={busy}>
            {t('mkt.studio.create')}
          </button>
        </div>
      </form>
    </Card>
  );
}
