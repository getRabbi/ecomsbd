'use client';

import Link from 'next/link';
import { useState, type ReactNode } from 'react';

import { Icon } from '@/components/icons';
import { PageHeader } from '@/components/shell';
import { Card, Chip, Drawer, EmptyState, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import type { StringKey } from '@/lib/i18n';
import { featureState, gateOfState, isEarly, type NetworkFeature } from '@/lib/features';
import { CHECKLIST, meGate, STRENGTH_HREF, type Gate, type NetworkAccess } from '@/lib/personas';

import { EarlyAccess } from './EarlyAccess';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

/**
 * WP "Two personas, one key": the network access parts every screen shares.
 * Browsing is open; an action that needs support's approval shows "Request
 * network access" (one optional note) in place of the action, never a dead
 * button and never a hidden menu.
 */

export function useNetworkAccess() {
  return useApi<NetworkAccess>('/network/access');
}

/** The request form: one optional note for support. */
export function RequestAccessDrawer({ onClose, onSent }: { onClose: () => void; onSent?: () => void }) {
  const { t } = useSession();
  const { reload } = useShop();
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function send() {
    setBusy(true);
    setError(null);
    try {
      await api.post('/network/access/request', { note: note.trim() || null });
      reload();
      onSent?.();
      onClose();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Drawer title={t('net.request')} onClose={onClose}>
      <div className="form" data-testid="network-request">
        <p className="card__hint">{t('net.requestBody')}</p>
        {error ? <ErrorState error={error} /> : null}
        <label className="field">
          <span className="field__label">{t('net.note')}</span>
          <textarea
            className="input"
            rows={3}
            maxLength={300}
            value={note}
            placeholder={t('net.notePlaceholder')}
            onChange={(event) => setNote(event.target.value)}
            data-testid="network-request-note"
          />
        </label>
        <div>
          <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void send()} data-testid="network-request-send">
            {t('net.send')}
          </button>
        </div>
      </div>
    </Drawer>
  );
}

/**
 * An action that needs network access. Open: the action itself (a link or a
 * button). Otherwise one honest control: request, pending, declined (ask
 * again) or not open yet.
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
  const { me } = useShop();
  const [asking, setAsking] = useState(false);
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
    <>
      <button
        type="button"
        className="btn btn--sm"
        onClick={() => setAsking(true)}
        title={label}
        data-testid={testId ? `${testId}-gated` : undefined}
        data-gate={gate}
      >
        <Icon name="lock" size={14} /> {t(gate === 'declined' ? 'net.requestAgain' : 'net.request')}
      </button>
      {asking ? <RequestAccessDrawer onClose={() => setAsking(false)} /> : null}
    </>
  );
}

/** Where a shop stands, as one card (Network Home, empty states). */
export function AccessStatus({ gate, reason }: { gate: Gate; reason?: string | null }) {
  const { t } = useSession();
  const [asking, setAsking] = useState(false);
  const [sent, setSent] = useState(false);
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
      {sent ? (
        <p className="notice notice--good" role="status">
          {t('net.sent')}
        </p>
      ) : null}
      {gate === 'request' || gate === 'declined' ? (
        <div>
          <button type="button" className="btn btn--primary btn--sm" onClick={() => setAsking(true)} data-testid="network-access-request">
            {t(gate === 'declined' ? 'net.requestAgain' : 'net.request')}
          </button>
        </div>
      ) : null}
      {asking ? <RequestAccessDrawer onClose={() => setAsking(false)} onSent={() => setSent(true)} /> : null}
    </div>
  );
}

const EMPTY: Record<'deals' | 'campaigns' | 'hires' | 'messages', { page: StringKey; title: StringKey; hint: StringKey }> = {
  deals: { page: 'nav.creatorDeals', title: 'net.empty.deals', hint: 'net.empty.dealsHint' },
  campaigns: { page: 'nav.creatorCampaigns', title: 'net.empty.campaigns', hint: 'net.empty.campaignsHint' },
  hires: { page: 'nav.creatorHires', title: 'net.empty.hires', hint: 'net.empty.hiresHint' },
  messages: { page: 'nav.messages', title: 'net.empty.messages', hint: 'net.empty.messagesHint' },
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
  if (!me) return null;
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
            <Link href="/creators/explore" className="btn btn--sm">
              {t('net.exploreCta')}
            </Link>
          }
        />
        <AccessStatus gate={gate} reason={access.data?.reason} />
      </Card>
    </div>
    </>
  );
}

/**
 * The Creator Studio's "Approval pending" banner: the checklist support looks
 * at (profile complete, channel connected, rate card), each with its fix.
 */
export function ApprovalBanner({ access }: { access: NetworkAccess | null }) {
  const { t } = useSession();
  const [asking, setAsking] = useState(false);
  if (!access || access.kind !== 'CREATOR' || access.approved) return null;
  const declined = access.status === 'DECLINED';
  return (
    <Card title={t(declined ? 'net.declined' : 'net.cr.pendingTitle')}>
      <div data-testid="approval-banner" data-status={access.status}>
        <p className="card__hint">
          {declined ? t('net.cr.declinedBody', { reason: access.reason ?? '—' }) : t('net.cr.pendingBody')}
        </p>
        <ul className="linklist">
          {CHECKLIST.map((item) => {
            const done = access.checklist?.[item.key] === true;
            return (
              <li key={item.key} className="homestep">
                <span className={`homestep__mark homestep__mark--${done ? 'done' : 'todo'}`} aria-hidden="true">
                  {done ? <Icon name="check" size={14} /> : null}
                </span>
                <span className="homestep__text">
                  <strong>{t(`net.cr.${item.key}` as StringKey)}</strong>
                </span>
                {done ? (
                  <Chip label={t('net.cr.done')} tone="good" />
                ) : (
                  <Link href={item.href} className="btn btn--sm">
                    {t('net.cr.fix')}
                  </Link>
                )}
              </li>
            );
          })}
        </ul>
        {declined ? (
          <button type="button" className="btn btn--primary btn--sm" onClick={() => setAsking(true)}>
            {t('net.requestAgain')}
          </button>
        ) : null}
        {asking ? <RequestAccessDrawer onClose={() => setAsking(false)} /> : null}
      </div>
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
  children,
}: {
  feature: NetworkFeature;
  title: StringKey;
  creator?: boolean;
  children: ReactNode;
}) {
  const { t } = useSession();
  const { me } = useShop();
  const state = featureState(me, feature);
  if (state === null) return null;
  if (!isEarly(state)) return <>{children}</>;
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
