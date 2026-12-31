'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import '@/lib/studio-final-register';
import '@/lib/studio-work-register';
import '@/components/studio/studio.css';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense, type ReactNode } from 'react';

import { useDiscoveryEvents } from '@/components/market/useDiscoveryEvents';
import { PaidWorkCard, StudioFeed } from '@/components/market/StudioFeed';
import { PageHeader } from '@/components/shell';
import { Card, Chip, EmptyState, ErrorState, LoadingBlock, Row } from '@/components/ui';
import { dateLine } from '@/lib/channel';
import { BRIEF_EVENTS, type Served } from '@/lib/hire-signals';
import type { OpportunityView } from '@/lib/hire-work';
import type { StringKey } from '@/lib/i18n';
import { money } from '@/lib/network';
import { featureOpen } from '@/lib/features';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

/**
 * D11, Analytics M1: Opportunities opens on the feed (For you · Following · New · Paid
 * work · Saved). Paid work lists briefs (spec §3.3, ranked by the API, WP-H5.4) only
 * while campaigns are open; otherwise its early-access card records interest.
 */
export default function OpportunitiesPage() {
  const { t } = useSession();
  const { me } = useShop();
  const briefs = featureOpen(me, 'campaigns');
  return (
    <>
      <PageHeader title={t('nav.opportunities')} subtitle={t('st.dealsHint')} />
      <div className="content stack">
        <section className="stack" data-testid="opportunities-deals">
          <Suspense fallback={<LoadingBlock rows={4} columns={2} />}>
            <Feed paidWork={briefs ? <Briefs /> : <PaidWorkCard state="EARLY_ACCESS" briefs={[]} where={null} />} />
          </Suspense>
        </section>
      </div>
    </>
  );
}

/** Home's "View all" opens the tab it is about (`?tab=paid_work`). */
function Feed({ paidWork }: { paidWork: ReactNode }) {
  const tab = useSearchParams().get('tab');
  return <StudioFeed key={tab} paidWork={paidWork} tab={tab} />;
}

function Briefs() {
  const { t, locale } = useSession();
  const feed = useApi<Served & { items: OpportunityView[] }>('/opportunities');
  const events = useDiscoveryEvents(BRIEF_EVENTS);
  return (
    <>
      <h2 className="card__title">{t('hire.w.opportunities')}</h2>
      <div className="stack" data-testid="opportunities-briefs">
        {feed.error ? <ErrorState error={feed.error} onRetry={feed.reload} /> : null}
        {!feed.data && !feed.error ? <LoadingBlock rows={3} columns={3} /> : null}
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
