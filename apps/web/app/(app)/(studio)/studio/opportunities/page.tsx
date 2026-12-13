'use client';

import Link from 'next/link';

import { useDiscoveryEvents } from '@/components/market/useDiscoveryEvents';
import { FeatureGate } from '@/components/network/Access';
import { PageHeader } from '@/components/shell';
import { Card, Chip, EmptyState, ErrorState, LoadingRows, Row } from '@/components/ui';
import { dateLine } from '@/lib/channel';
import { BRIEF_EVENTS, type Served } from '@/lib/hire-signals';
import type { OpportunityView } from '@/lib/hire-work';
import type { StringKey } from '@/lib/i18n';
import { money } from '@/lib/network';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/** Open briefs for this creator (spec §3.3), ranked by the API (WP-H5.4). D11: early access while campaigns are off. */
export default function OpportunitiesPage() {
  return (
    <FeatureGate feature="campaigns" title="nav.opportunities" creator>
      <Opportunities />
    </FeatureGate>
  );
}

function Opportunities() {
  const { t, locale } = useSession();
  const feed = useApi<Served & { items: OpportunityView[] }>('/opportunities');
  const events = useDiscoveryEvents(BRIEF_EVENTS);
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
        {feed.data?.items.map((o, index) => {
          const until = o.brief.timeline?.apply_until;
          const max = o.brief.per_creator_max_paisa;
          const where = { surface: 'opportunities', request_id: feed.data?.request_id ?? '', position: index + 1 };
          return (
            <div key={o.id} ref={events.watch(o.id, where)}>
              <Card
                title={String(o.brief.title ?? '')}
                actions={o.invited ? <Chip label={t('hire.w.invitedChip')} tone="good" /> : null}
              >
                {typeof max === 'number' ? (
                  <Row label={t('hire.w.perCreatorMax', { amount: money(max, locale) })} value={t('hire.w.bidsBand', { band: o.bids })} />
                ) : null}
                {until ? <Row label={t('hire.w.applyUntil')} value={dateLine(until, locale)} /> : null}
                {o.answered ? <p className="muted">{t('hire.i.answered')}</p> : null}
                <div className="toolbar">
                  {o.reasons.length === 0
                    ? (o.fit ?? []).map((f) => <Chip key={f} label={t(`hire.i.fit.${f}` as StringKey)} tone="good" />)
                    : null}
                  {o.reasons.map((r) => (
                    <Chip key={r} label={t(`hire.w.reason.${r}` as StringKey)} tone="warn" />
                  ))}
                </div>
                <Link className="btn btn--primary" href={`/studio/opportunities/${o.id}`}>
                  {t(o.reasons.length ? 'hire.w.item' : 'hire.w.submitBid')}
                </Link>
              </Card>
            </div>
          );
        })}
      </div>
    </>
  );
}
