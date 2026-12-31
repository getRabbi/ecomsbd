'use client';

import Link from 'next/link';

import { Panel, Pill, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import type { CampaignView } from '@/lib/hire-work';
import type { StringKey } from '@/lib/i18n';
import { useApi } from '@/lib/useApi';

/** V6 WP-H2.5: the briefs for many creators (never the SMS campaigns at `/campaigns`). */
export function Briefs() {
  const { t, money, dayMonth } = useSums();
  const campaigns = useApi<{ items: CampaignView[] }>('/hire/campaigns');
  if (campaigns.error && !campaigns.data) return <ErrorState error={campaigns.error} onRetry={campaigns.reload} />;
  if (!campaigns.data?.items.length) return null;
  return (
    <Panel title={t('s.work.briefs')} testId="briefs">
      <ul className="sl-list">
        {campaigns.data.items.map((one) => (
          <li key={one.id}>
            <span className="sl-list__words">
              <Link href={`/creators/campaigns/${one.id}`}>
                <b>{one.title}</b>
              </Link>
              <small>{t('s.brief.line', { sum: money(one.budget_paisa), day: dayMonth(one.apply_until) })}</small>
              {one.rejected_reason ? <small>{one.rejected_reason}</small> : null}
            </span>
            <Pill tone={one.accepting ? 'good' : 'plain'}>{t(`hire.w.state.${one.state}` as StringKey)}</Pill>
            <Link className="sf-btn" href={`/creators/campaigns/${one.id}`}>
              {t('s.brief.open')}
            </Link>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
