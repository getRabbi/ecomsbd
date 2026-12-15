'use client';

import Link from 'next/link';

import { PageHeader } from '@/components/shell';
import { Card, Chip, EmptyState, ErrorState, LoadingBlock, Row } from '@/components/ui';
import { dateLine } from '@/lib/channel';
import type { CampaignView } from '@/lib/hire-work';
import type { StringKey } from '@/lib/i18n';
import { money } from '@/lib/network';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/** V6 WP-H2.5: the shop's hire campaigns (never the SMS campaigns at `/campaigns`). */
export default function HireCampaignsPage() {
  const { t, locale } = useSession();
  const campaigns = useApi<{ items: CampaignView[] }>('/hire/campaigns');
  return (
    <>
      <PageHeader
        title={t('hire.w.campaigns')}
        subtitle={t('hire.w.campaignsHint')}
        actions={
          <div className="toolbar">
            <Link className="btn" href="/creators/hires">
              {t('hire.w.hires')}
            </Link>
            <Link className="btn btn--primary" href="/creators/campaigns/new">
              {t('hire.w.newCampaign')}
            </Link>
          </div>
        }
      />
      <div className="content">
        {campaigns.error ? <ErrorState error={campaigns.error} onRetry={campaigns.reload} /> : null}
        {!campaigns.data && !campaigns.error ? <LoadingBlock rows={3} columns={3} /> : null}
        {campaigns.data && campaigns.data.items.length === 0 ? (
          <Card>
            <EmptyState
              title={t('hire.w.noCampaigns')}
              hint={t('campaigns.emptyHint')}
              action={
                <Link className="btn btn--sm btn--primary" href="/creators/campaigns/new">
                  {t('hire.w.newCampaign')}
                </Link>
              }
            />
          </Card>
        ) : null}
        {campaigns.data?.items.map((c) => (
          <Card
            key={c.id}
            title={c.title}
            actions={<Chip label={t(`hire.w.state.${c.state}` as StringKey)} tone={c.accepting ? 'good' : 'neutral'} />}
          >
            <Row label={t('hire.w.budget')} value={money(c.budget_paisa, locale)} />
            <Row label={t('hire.w.applyUntil')} value={dateLine(c.apply_until, locale)} />
            {c.rejected_reason ? <p className="notice notice--warn">{c.rejected_reason}</p> : null}
            <Link className="btn" href={`/creators/campaigns/${c.id}`}>
              {t('hire.w.bids')}
            </Link>
          </Card>
        ))}
      </div>
    </>
  );
}
