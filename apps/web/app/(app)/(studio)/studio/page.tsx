'use client';

import Link from 'next/link';
import { useState, type FormEvent } from 'react';

import { StudioFeed } from '@/components/market/StudioFeed';
import { ApprovalBanner, StrengthMeter, useNetworkAccess } from '@/components/network/Access';
import { StudioOnboarding } from '@/components/market/StudioOnboarding';
import { PageHeader } from '@/components/shell';
import { Card, EmptyState, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import type { OpportunityView } from '@/lib/hire-work';
import type { CreatorProfileView } from '@/lib/market';
import type { EarningsSummary } from '@/lib/market-deals';
import { forgetRef, rememberRef } from '@/lib/market-growth';
import { workspaceKind } from '@/lib/me';
import { formatPaisa } from '@/lib/money';
import { forgetInvite, rememberInvite } from '@/lib/personas';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { featureOpen } from '@/lib/features';
import { useApi } from '@/lib/useApi';

/**
 * The creator Studio's home (V5 §5.3).
 *
 * * From a shop (or no workspace): open the creator workspace this person
 *   already owns, or create one while sign-up is open (`POST /v1/creators`).
 * * In a creator workspace: onboarding until the profile is complete, then
 *   the discovery feed (For you, Trending, New, Following, search; M5.8).
 *
 * WP "Two personas" (B3): this is the Creator Studio's Home. While support
 * reviews the Studio, the approval checklist; then the profile-strength meter,
 * earnings and the opportunities that match. Sign-up always makes a Studio
 * (status REQUESTED until support approves it); a shop's invite link
 * (`?invite=`) is kept across sign-in and sent with it.
 */
export default function StudioPage() {
  const { t } = useSession();
  const { me, current, switchShop } = useShop();
  const creator = workspaceKind(current ?? undefined) === 'CREATOR';
  const profile = useApi<CreatorProfileView>(creator ? '/market/creator/profile' : null);

  return (
    <>
      <PageHeader
        title={creator ? t('nav.home') : t('mkt.studioTitle')}
        subtitle={creator ? t('net.home.subtitle') : t('mkt.studioSubtitle')}
      />
      <div className="content">
        {!creator && me ? <BecomeCreator me={me} onSwitch={(id) => switchShop(id, '/studio')} /> : null}
        {creator ? <CreatorHome /> : null}
        {creator && profile.error ? <ErrorState error={profile.error} onRetry={profile.reload} /> : null}
        {creator && profile.data && profile.data.next_step !== 'DONE' ? (
          <StudioOnboarding key={profile.data.next_step} profile={profile.data} onChanged={profile.reload} />
        ) : null}
        {creator && profile.data?.next_step === 'DONE' ? <StudioFeed /> : null}
      </div>
    </>
  );
}

function CreatorHome() {
  const { t, locale } = useSession();
  const access = useNetworkAccess();
  const earnings = useApi<EarningsSummary>('/market/earnings/summary');
  const { me } = useShop();
  const matches = useApi<{ items: OpportunityView[] }>(featureOpen(me, 'campaigns') ? '/opportunities' : null);
  const buckets = earnings.data?.buckets;
  const top = (matches.data?.items ?? []).filter((item) => item.accepting && !item.answered).slice(0, 3);
  return (
    <>
      <ApprovalBanner access={access.data ?? null} />
      <div className="grid2">
        <StrengthMeter strength={access.data?.strength} />
        <Card title={t('net.home.earnings')}>
          <div className="minitiles" data-testid="studio-earnings">
            {(['pending', 'due', 'paid'] as const).map((key) => (
              <div key={key} className="mini">
                <span className="tile__label">{t(`earn.bucket.${key}`)}</span>
                <span className="mini__value">{formatPaisa(buckets?.[key]?.amount_paisa ?? 0, { locale })}</span>
              </div>
            ))}
          </div>
          <Link href="/studio/earnings" className="btn btn--sm">
            {t('net.work.open')}
          </Link>
        </Card>
      </div>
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
    </>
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
