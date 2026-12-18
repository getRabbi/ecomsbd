'use client';

import Link from 'next/link';
import { useState } from 'react';

import { Icon } from '@/components/icons';
import { Card, Chip, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { mayEditShopProfile } from '@/lib/features';
import type { StringKey } from '@/lib/i18n';
import {
  VERIFY_HREF,
  VERIFY_ITEMS,
  verificationState,
  type NetworkAccess,
  type VerificationState,
} from '@/lib/personas';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

const TONE: Record<VerificationState, 'neutral' | 'warn' | 'good' | 'bad'> = {
  NOT_SUBMITTED: 'neutral',
  IN_REVIEW: 'warn',
  VERIFIED: 'good',
  NEEDS_CHANGES: 'bad',
};

/**
 * R2 R3: the account's verification (Home of both apps, and Settings). Everyone
 * joins freely; publishing, inviting, applying, taking deals, messaging and
 * appearing in search wait for staff, who check every account by hand. The
 * checklist decides when "Submit for verification" is allowed. No review time is
 * promised anywhere.
 *
 * `hideWhenVerified`: Home shows nothing once the account is verified; Settings
 * keeps the card with its "Verified" state.
 */
export function VerificationCard({ hideWhenVerified = false }: { hideWhenVerified?: boolean }) {
  const { t } = useSession();
  const { me, can, reload: reloadMe } = useShop();
  const access = useApi<NetworkAccess>('/network/access');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [sent, setSent] = useState(false);

  if (access.error) return <ErrorState error={access.error} onRetry={access.reload} />;
  const data = access.data;
  if (!data) return null;
  const state = verificationState(data);
  if (hideWhenVerified && state === 'VERIFIED') return null;
  const missing = new Set(data.verification?.missing ?? []);
  const items = VERIFY_ITEMS[data.kind];
  const mayAct = can('settings.manage') || mayEditShopProfile(me, can);
  const canSubmit = (state === 'NOT_SUBMITTED' || state === 'NEEDS_CHANGES') && missing.size === 0 && mayAct;

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await api.post('/network/verification/submit');
      setSent(true);
      access.reload();
      reloadMe();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  const body =
    state === 'VERIFIED'
      ? t('net.v.verifiedBody')
      : state === 'IN_REVIEW'
        ? t('net.pendingBody')
        : state === 'NEEDS_CHANGES'
          ? t('net.declinedBody', { reason: data.verification?.reason ?? data.reason ?? '—' })
          : t('net.v.body');

  return (
    <Card
      title={t('net.v.title')}
      actions={<Chip label={t(`net.v.${state}` as StringKey)} tone={TONE[state]} />}
    >
      <div id="verification" className="form" data-testid="verification" data-state={state}>
        <p className="card__hint">{body}</p>
        {error ? <ErrorState error={error} /> : null}
        {state !== 'VERIFIED' && state !== 'IN_REVIEW' ? (
          <ul className="linklist" data-testid="verification-checklist">
            {items.map((item) => {
              const done = !missing.has(item);
              return (
                <li key={item} className="homestep" data-item={item} data-done={done}>
                  <span className={`homestep__mark homestep__mark--${done ? 'done' : 'todo'}`} aria-hidden="true">
                    {done ? <Icon name="check" size={14} /> : null}
                  </span>
                  <span className="homestep__text">
                    <strong>{t(`net.v.item.${item}` as StringKey)}</strong>
                  </span>
                  {done ? (
                    <Chip label={t('net.cr.done')} tone="good" />
                  ) : (
                    <Link href={VERIFY_HREF[item]} className="btn btn--sm">
                      {t('net.cr.fix')}
                    </Link>
                  )}
                </li>
              );
            })}
          </ul>
        ) : null}
        {sent && state === 'IN_REVIEW' ? (
          <p className="notice notice--good" role="status">
            {t('net.v.submitted')}
          </p>
        ) : null}
        {state === 'NOT_SUBMITTED' || state === 'NEEDS_CHANGES' ? (
          mayAct ? (
            <div>
              <button
                type="button"
                className="btn btn--primary btn--sm"
                disabled={!canSubmit || busy}
                onClick={() => void submit()}
                data-testid="verification-submit"
              >
                {t('net.v.submit')}
              </button>
              {/* Q-1 item 5: say why the one button waits, instead of a silent grey button. */}
              {missing.size > 0 ? (
                <p className="card__hint" data-testid="verification-finish-first">
                  {t('net.v.finishFirst', { n: missing.size })}
                </p>
              ) : null}
            </div>
          ) : (
            <p className="card__hint">{t('net.v.ownerOnly')}</p>
          )
        ) : null}
      </div>
    </Card>
  );
}
