'use client';

import { useState } from 'react';

import { Card, Chip, EmptyState, ErrorState } from '@/components/ui';
import type { StringKey } from '@/lib/i18n';
import { boostActive, referralUrl, type ReferralSummary } from '@/lib/market-growth';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/**
 * Studio "Invite creators" (V5 WP-M6.3): the creator's link, whether the
 * ranking boost is on, and who joined from the link (handle once onboarded).
 * The reward is visibility only; no amount appears here.
 */
export function ReferralCard() {
  const { t, locale } = useSession();
  const summary = useApi<ReferralSummary>('/market/creator/referrals');
  const [copied, setCopied] = useState(false);
  const data = summary.data;
  const url = data?.code ? referralUrl(data.code) : null;
  const date = (iso: string) => new Date(iso).toLocaleDateString(locale === 'bn' ? 'bn-BD' : 'en-GB');

  async function copy(value: string) {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return (
    <Card title={t('growth.ref.title')} hint={t('growth.ref.body', { days: data?.boost_days ?? 30 })}>
      {summary.error ? <ErrorState error={summary.error} onRetry={summary.reload} /> : null}
      {data && !url ? <EmptyState title={t('growth.ref.noCode')} /> : null}
      {url ? (
        <span style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
          <input className="input" readOnly value={url} aria-label={t('growth.ref.title')} style={{ flex: 1, minWidth: 0 }} />
          <button type="button" className="btn btn--sm" onClick={() => void copy(url)}>
            {copied ? t('growth.ref.copied') : t('growth.ref.copy')}
          </button>
        </span>
      ) : null}
      {data ? (
        <p style={{ margin: '0 0 8px' }}>
          {data.boost_until && boostActive(data.boost_until)
            ? t('growth.ref.boostOn', { date: date(data.boost_until) })
            : t('growth.ref.boostOff')}
          {' · '}
          {t('growth.ref.invited', { count: data.items.length })}
        </p>
      ) : null}
      {data?.items.length ? (
        <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 6 }}>
          {data.items.map((item) => (
            <li key={item.id} style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              <span style={{ overflowWrap: 'anywhere' }}>{item.handle ? `@${item.handle}` : t('growth.ref.unnamed')}</span>
              <Chip
                label={t(`growth.ref.state.${item.state}` as StringKey)}
                tone={item.state === 'REWARDED' ? 'good' : 'neutral'}
              />
            </li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}
