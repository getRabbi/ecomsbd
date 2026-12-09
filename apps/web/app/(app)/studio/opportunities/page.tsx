'use client';

import Link from 'next/link';

import { PageHeader } from '@/components/shell';
import { Card, Chip, EmptyState, ErrorState, LoadingRows, Row } from '@/components/ui';
import { dateLine } from '@/lib/channel';
import type { OpportunityView } from '@/lib/hire-work';
import type { StringKey } from '@/lib/i18n';
import { money } from '@/lib/network';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/** V6 WP-H2.5: open briefs for this creator (spec §3.3; newest first until H5.4). */
export default function OpportunitiesPage() {
  const { t, locale } = useSession();
  const feed = useApi<{ items: OpportunityView[] }>('/opportunities');
  return (
    <>
      <PageHeader title={t('hire.w.opportunities')} subtitle={t('hire.w.opportunitiesHint')} />
      <div className="content">
        {feed.error ? <ErrorState error={feed.error} onRetry={feed.reload} /> : null}
        {!feed.data && !feed.error ? <LoadingRows rows={3} columns={3} /> : null}
        {feed.data && feed.data.items.length === 0 ? (
          <Card>
            <EmptyState title={t('hire.w.noOpportunities')} />
          </Card>
        ) : null}
        {feed.data?.items.map((o) => {
          const until = o.brief.timeline?.apply_until;
          const max = o.brief.per_creator_max_paisa;
          return (
            <Card
              key={o.id}
              title={String(o.brief.title ?? '')}
              actions={o.invited ? <Chip label={t('hire.w.invitedChip')} tone="good" /> : null}
            >
              {typeof max === 'number' ? (
                <Row label={t('hire.w.perCreatorMax', { amount: money(max, locale) })} value={t('hire.w.bidsBand', { band: o.bids })} />
              ) : null}
              {until ? <Row label={t('hire.w.applyUntil')} value={dateLine(until, locale)} /> : null}
              <div className="toolbar">
                {o.reasons.map((r) => (
                  <Chip key={r} label={t(`hire.w.reason.${r}` as StringKey)} tone="warn" />
                ))}
              </div>
              <Link className="btn btn--primary" href={`/studio/opportunities/${o.id}`}>
                {t(o.reasons.length ? 'hire.w.item' : 'hire.w.submitBid')}
              </Link>
            </Card>
          );
        })}
      </div>
    </>
  );
}
