'use client';

// This screen's strings load with it.
import '@/lib/network-screen-register';
import Link from 'next/link';
import { Fragment, useState, type FormEvent, type ReactNode } from 'react';

import { useNetworkAccess } from '@/components/network/Access';
import type { DealFeed } from '@/components/market-v2/DealCards';
import { DealDeck } from '@/components/market-v2/DealDeck';
import { LevelPanel, MoneyPanel, ProfileViews, ShareAndEarn, WaitingForYou } from '@/components/market-v2/StudioHome';
import { StudioToday } from '@/components/market-v2/StudioToday';
import { PaidBriefsCard, StudioActivity } from '@/components/network/StudioHomeBlocks';
import { AffiliateProducts, PaidCampaigns } from '@/components/studio/HomeOffers';
import { SetupLine } from '@/components/studio/SetupLine';
import { WhenNear } from '@/components/WhenNear';
import { PageHeader } from '@/components/shell';
import { Card, EmptyState, ErrorState, LoadingBlock, PageSkeleton } from '@/components/ui';
import { api } from '@/lib/api';
import type { CreatorProfileView } from '@/lib/market';
import type { ContractView } from '@/lib/market-deals';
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
 * * In a creator workspace: what earns money first.
 *
 * WP "Two personas" (B3): this is the Creator Studio's Home. Sign-up always makes a Studio
 * (status REQUESTED until support approves it); a shop's invite link (`?invite=`) is kept
 * across sign-in and sent with it.
 *
 * Studio final (D13-D15): one line about the creator's own account, then paid campaigns,
 * then products to earn on. The first questions, the photo and the checklist are on Profile
 * and Settings; the line leads there. Under them the blocks of Marketplace V2: the money and
 * what waits, Today, the five of the day, sharing, the level and who looked.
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
        <BecomeCreator me={me} onSwitch={switchShop} />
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
  const phone = useMediaQuery('(max-width: 767px)');
  const approved = creatorActs(me);
  const ready = profile.data?.next_step === 'DONE';
  const handle = profile.data?.handle;
  const name = firstName(shownShop(me)?.name ?? '');
  const orders = counts.data?.orders_week ?? 0;
  const matches = today.data?.matches;
  // Which products they already have a link for; asked only when there can be one.
  const contracts = useApi<{ items: ContractView[] }>(counts.data?.contracts ? '/market/contracts' : null);
  const tenant = shownShop(me)?.id;

  const blocks = {
    money: near(<MoneyPanel />),
    waiting: <WaitingForYou counts={counts} toReview={toReview.data?.pending} />,
    deck: matches?.items.length ? <DealDeck key={matches.next_at} matches={matches} /> : null,
    share: near(<ShareAndEarn />),
    level: near(<LevelPanel />),
    views: near(<ProfileViews />),
  };
  const show = (id: keyof typeof blocks) => <Fragment key={id}>{blocks[id]}</Fragment>;

  return (
    <>
      <div className="sf-hello">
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
      </div>
      <div className="content stack">
        <div className="mv-page">
          {access.data && profile.data && tenant ? <SetupLine access={access.data} basics={!ready} tenantId={tenant} /> : null}
          {profile.error ? <ErrorState error={profile.error} onRetry={profile.reload} /> : null}
          {featureOpen(me, 'campaigns') ? <PaidCampaigns /> : null}
          {ready ? <Products contracts={contracts.data?.items} /> : null}
          {phone ? (
            <>
              {show('money')}
              {show('waiting')}
              <StudioToday today={today} />
              {(['share', 'deck', 'level', 'views'] as const).map(show)}
            </>
          ) : (
            <>
              <div className="mv-pair">
                {show('money')}
                {show('waiting')}
              </div>
              <StudioToday today={today} />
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
              <StudioActivity />
              <PaidBriefsCard />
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

function Products({ contracts }: { contracts: ContractView[] | undefined }) {
  return <AffiliateProducts feed={useApi<DealFeed>('/discovery/feed', { surface: 'for_you', platform: 'web' })} contracts={contracts} />;
}

function BecomeCreator({
  me,
  onSwitch,
}: {
  me: NonNullable<ReturnType<typeof useShop>['me']>;
  onSwitch: (tenantId: string, landOn: string) => Promise<void>;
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
      await onSwitch(created.tenant_id, '/studio/setup');
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  if (owned) {
    return (
      <Card title={t('mkt.studio.createTitle')}>
        <button type="button" className="btn btn--primary" onClick={() => void onSwitch(owned.id, '/studio')}>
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
