'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import Link from 'next/link';
import type { ReactNode } from 'react';

import { Icon } from '@/components/icons';
import { PageHeader } from '@/components/shell';
import { Card, EmptyState, LoadingBlock, PageSkeleton } from '@/components/ui';
import type { StringKey } from '@/lib/i18n';
import { featureState, gateOfState, isEarly, type NetworkFeature } from '@/lib/features';
import { workspaceKind } from '@/lib/me';
import { meGate, STRENGTH_HREF, verifyHref, type Gate, type NetworkAccess } from '@/lib/personas';

import { EarlyAccess } from './EarlyAccess';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

/**
 * WP "Two personas, one key", R2 R3: the access parts every screen shares.
 * Browsing is open; an action that needs a verified account shows "Verify your
 * account to use this" (a link to the checklist) in place of the action, never a
 * dead button and never a hidden menu. "Request access" is gone.
 */

export function useNetworkAccess() {
  return useApi<NetworkAccess>('/network/access');
}

/**
 * An action that needs a verified account. Open: the action itself (a link or a
 * button). Otherwise one honest control: verify (the checklist), in review,
 * needs changes (the checklist) or not open yet.
 */
export function GatedAction({
  available,
  feature,
  label,
  href,
  onClick,
  primary = false,
  testId,
}: {
  /** Old capability field; `feature` (D7, `/me.network_features`) wins when given. */
  available?: boolean | undefined;
  feature?: NetworkFeature;
  label: string;
  href?: string;
  onClick?: () => void;
  primary?: boolean;
  testId?: string;
}) {
  const { t } = useSession();
  const { me, current } = useShop();
  const gate = feature ? gateOfState(featureState(me, feature)) : meGate(me, available);
  const className = `btn btn--sm${primary ? ' btn--primary' : ''}`;

  if (gate === 'open') {
    return href ? (
      <Link href={href} className={className} data-testid={testId}>
        {label}
      </Link>
    ) : (
      <button type="button" className={className} onClick={onClick} data-testid={testId}>
        {label}
      </button>
    );
  }
  if (gate === 'pending' || gate === 'closed') {
    return (
      <button
        type="button"
        className="btn btn--sm"
        disabled
        title={t(gate === 'pending' ? 'net.pendingBody' : 'net.closedBody')}
        data-testid={testId ? `${testId}-gated` : undefined}
        data-gate={gate}
      >
        {label} · {t(gate === 'pending' ? 'net.pending' : 'net.closed')}
      </button>
    );
  }
  return (
    <Link
      href={verifyHref(workspaceKind(current ?? undefined))}
      className="btn btn--sm"
      title={label}
      data-testid={testId ? `${testId}-gated` : undefined}
      data-gate={gate}
    >
      <Icon name="lock" size={14} /> {t(gate === 'declined' ? 'net.declined' : 'net.verify')}
    </Link>
  );
}

/** Where the account stands, as one box (empty states): verify, in review, needs changes. */
export function AccessStatus({ gate, reason }: { gate: Gate; reason?: string | null }) {
  const { t } = useSession();
  const { current } = useShop();
  if (gate === 'open') return null;
  const title = gate === 'pending' ? 'net.pending' : gate === 'declined' ? 'net.declined' : gate === 'closed' ? 'net.closed' : 'net.cardTitle';
  const body =
    gate === 'pending'
      ? t('net.pendingBody')
      : gate === 'declined'
        ? t('net.declinedBody', { reason: reason ?? '—' })
        : gate === 'closed'
          ? t('net.closedBody')
          : t('net.cardBody');
  return (
    <div className="gatebox" data-testid="network-access" data-gate={gate}>
      <strong>{t(title)}</strong>
      <span className="card__hint">{body}</span>
      {gate === 'request' || gate === 'declined' ? (
        <div>
          <Link href={verifyHref(workspaceKind(current ?? undefined))} className="btn btn--primary btn--sm" data-testid="network-access-verify">
            {t('net.verifyOpen')}
          </Link>
        </div>
      ) : null}
    </div>
  );
}

const EMPTY: Record<'deals' | 'campaigns' | 'hires' | 'messages' | 'payments' | 'analytics', { page: StringKey; title: StringKey; hint: StringKey }> = {
  deals: { page: 'nav.creatorDeals', title: 'net.empty.deals', hint: 'net.empty.dealsHint' },
  campaigns: { page: 'nav.creatorCampaigns', title: 'net.empty.campaigns', hint: 'net.empty.campaignsHint' },
  hires: { page: 'nav.creatorHires', title: 'net.empty.hires', hint: 'net.empty.hiresHint' },
  messages: { page: 'nav.messages', title: 'net.empty.messages', hint: 'net.empty.messagesHint' },
  payments: { page: 'nav.payments', title: 'net.empty.payments', hint: 'net.empty.paymentsHint' },
  analytics: { page: 'an.title', title: 'net.empty.analytics', hint: 'net.empty.analyticsHint' },
};

/**
 * A seller screen whose API answers only with network access (Deals,
 * Campaigns, Hires, Messages): the screen itself once open, otherwise a clear
 * empty state that says what the screen is for and how to get there.
 */
export function NetworkGate({
  feature,
  screen,
  children,
}: {
  /** D7: the screen's feature; its API is called only while the feature is OPEN. */
  feature: NetworkFeature;
  screen: keyof typeof EMPTY;
  children: ReactNode;
}) {
  const { t } = useSession();
  const { me } = useShop();
  const state = featureState(me, feature);
  const gate = gateOfState(state);
  // The decline reason is the only thing the screen needs from support's review.
  const access = useApi<NetworkAccess>(gate === 'declined' ? '/network/access' : null);
  if (!me) return <PageSkeleton />;
  if (gate === 'open') return <>{children}</>;
  if (isEarly(state)) return <EarlyAccess feature={feature} title={EMPTY[screen].page} />;
  const copy = EMPTY[screen];
  return (
    <>
    <PageHeader title={t(copy.page)} />
    <div className="content" data-testid={`network-empty-${screen}`}>
      <Card>
        <EmptyState
          title={t(copy.title)}
          hint={t(copy.hint)}
          action={
            <div className="chiprow">
              <Link href="/creators/explore" className="btn btn--sm">
                {t('net.exploreCta')}
              </Link>
              {screen === 'deals' && gate !== 'closed' ? (
                <Link href="/creators/deals/new" className="btn btn--sm" data-testid="draft-listing">
                  {t('net.draftDeal')}
                </Link>
              ) : null}
            </div>
          }
        />
        <AccessStatus gate={gate} reason={access.data?.reason} />
      </Card>
    </div>
    </>
  );
}

/**
 * U4 (D7): inside Creators, what a shop sees while creator deals are not open for
 * it: the commission-deal early-access explainer, or where its verification
 * stands. Never the API's "Your role does not allow this" error.
 */
export function DealsNotOpen() {
  const { t } = useSession();
  const { me } = useShop();
  const state = featureState(me, 'deals');
  const gate = gateOfState(state);
  const access = useApi<NetworkAccess>(gate === 'declined' ? '/network/access' : null);
  if (!me) return <LoadingBlock />;
  if (isEarly(state)) return <EarlyAccess feature="deals" title="nav.creators" inline />;
  if (gate === 'open') {
    // Open for the shop, but this member's role has no network view.
    return (
      <Card>
        <EmptyState title={t('err.forbidden')} />
      </Card>
    );
  }
  return (
    <Card>
      <AccessStatus gate={gate} reason={access.data?.reason} />
    </Card>
  );
}

/** The profile-strength meter with the missing parts, each linked to its fix. */
export function StrengthMeter({ strength }: { strength: NetworkAccess['strength'] }) {
  const { t } = useSession();
  if (!strength) return null;
  return (
    <Card title={t('net.strength')} hint={t('net.strengthScore', { score: strength.score })}>
      <div className="meter" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={strength.score} aria-label={t('net.strength')}>
        <div className="meter__fill" style={{ width: `${Math.max(0, Math.min(100, strength.score))}%` }} />
      </div>
      {strength.missing.length ? (
        <ul className="linklist" data-testid="strength-missing">
          {strength.missing.map((part) => (
            <li key={part} className="homestep">
              <span className="homestep__mark homestep__mark--todo" aria-hidden="true" />
              <span className="homestep__text">{t(`net.strength.${part}` as StringKey)}</span>
              <Link href={STRENGTH_HREF[part]} className="btn btn--sm">
                {t('net.cr.fix')}
              </Link>
            </li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}

/**
 * D7 for screens outside the seller's `/creators` layout (the Studio's briefs,
 * Explore): the screen renders, and so calls its API, only once `/me` answers and
 * its feature is not switched off. A switched-off paid-work feature shows the
 * early-access explainer; anything else switched off says so plainly. Approval
 * states still render the screen: browsing needs no approval, acting is gated by
 * `GatedAction` and the API.
 */
export function FeatureGate({
  feature,
  title,
  creator = false,
  open = false,
  children,
}: {
  feature: NetworkFeature;
  title: StringKey;
  creator?: boolean;
  /** There is something of this workspace to show, whatever the feature's state. */
  open?: boolean;
  children: ReactNode;
}) {
  const { t } = useSession();
  const { me } = useShop();
  const state = featureState(me, feature);
  if (state === null) return <PageSkeleton />;
  if (open || !isEarly(state)) return <>{children}</>;
  if (feature === 'campaigns' || feature === 'direct_hire') {
    return <EarlyAccess feature={feature} title={title} creator={creator} />;
  }
  return (
    <>
      <PageHeader title={t(title)} />
      <div className="content" data-testid={`feature-early-${feature}`}>
        <Card>
          <EmptyState title={t('ea.state.early')} hint={t('ea.body')} />
        </Card>
      </div>
    </>
  );
}
