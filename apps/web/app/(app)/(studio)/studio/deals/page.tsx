'use client';

import Link from 'next/link';
import { Suspense, useState } from 'react';

import { ContractCard } from '@/components/market/ContractCard';
import { PageHeader } from '@/components/shell';
import { Card, Chip, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import { inviteLine, offerExtras, type ApplicationView, type ContractView, type InviteView } from '@/lib/market-deals';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';
import { useReviewDeals } from '@/lib/use-review-deals';

/**
 * "My deals" (V5 §5.3.6): invites waiting for an answer, applications, then
 * every contract with its clicks, code, links and posts.
 */
export default function StudioDealsPage() {
  return (
    <Suspense fallback={null}>
      <MyDeals />
    </Suspense>
  );
}

function MyDeals() {
  const { t, locale } = useSession();
  const contracts = useApi<{ items: ContractView[] }>('/market/contracts');
  const invites = useApi<{ items: InviteView[] }>('/market/invites', { state: 'PENDING' });
  const applications = useApi<{ items: ApplicationView[] }>('/market/applications');
  const [error, setError] = useState<unknown>(null);

  async function act(path: string) {
    setError(null);
    try {
      await api.post(path);
      contracts.reload();
      invites.reload();
      applications.reload();
    } catch (caught) {
      setError(caught);
    }
  }

  const title = (item: { listing: { title_en?: string; title_bn?: string | null } }) =>
    (locale === 'bn' ? item.listing.title_bn : null) ?? item.listing.title_en ?? '';
  const pending = (applications.data?.items ?? []).filter((item) => item.state === 'PENDING');
  const { items, opens } = useReviewDeals(contracts.data?.items ?? []);

  return (
    <>
      <PageHeader title={t('deal.mine.title')} subtitle={t('mkt.studioSubtitle')} />
      <div className="content">
        {error ? <ErrorState error={error} /> : null}
        {contracts.error ? <ErrorState error={contracts.error} onRetry={contracts.reload} /> : null}
        {/* P2 #3: a placeholder, not a blank area, until the deals answer. */}
        {contracts.loading ? (
          <Card>
            <LoadingBlock rows={3} />
          </Card>
        ) : null}
        {(invites.data?.items ?? []).map((invite) => (
          <Card key={invite.id} title={`${t('deal.invite.title')}: ${title(invite)}`} hint={inviteLine(invite, t, (paisa) => formatPaisa(paisa, { locale }), locale)}>
            {offerExtras(invite.terms, t, locale).length ? <p className="card__hint">{offerExtras(invite.terms, t, locale).join(' · ')}</p> : null}
            {invite.note ? <p>{invite.note}</p> : null}
            {invite.deal_full ? <p className="notice" data-testid="invite-full">{t('deal.invite.full')}</p> : null}
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {invite.deal_full ? null : (
                <button type="button" className="btn btn--primary btn--sm" onClick={() => void act(`/market/invites/${invite.id}/accept`)}>
                  {t('deal.invite.accept')}
                </button>
              )}
              <button type="button" className="btn btn--sm" onClick={() => void act(`/market/invites/${invite.id}/decline`)}>
                {t(invite.deal_full ? 'deal.invite.dismiss' : 'deal.invite.decline')}
              </button>
              {invite.listing.slug && invite.listing.status === 'ACTIVE' ? (
                <Link className="btn btn--ghost btn--sm" href={`/studio/deals/${encodeURIComponent(invite.listing.slug)}`}>
                  {t('deal.open')}
                </Link>
              ) : null}
            </div>
          </Card>
        ))}
        {pending.map((application) => (
          <Card key={application.id} title={title(application)} hint={application.counterpart.name} actions={<Chip label={t('deal.state.PENDING')} tone="warn" />}>
            <button type="button" className="btn btn--ghost btn--sm" onClick={() => void act(`/market/applications/${application.id}/withdraw`)}>
              {t('deal.withdraw')}
            </button>
          </Card>
        ))}
        {contracts.data && items.length === 0 && pending.length === 0 ? (
          <Card>
            <EmptyState
              title={t('deal.mine.empty')}
              action={
                <Link className="btn btn--primary" href="/studio">
                  {t('deal.feed.title')}
                </Link>
              }
            />
          </Card>
        ) : null}
        {items.map((contract) => (
          <ContractCard key={contract.id} contract={contract} side="CREATOR" reviewsOpen={opens(contract)} onChanged={contracts.reload} />
        ))}
      </div>
    </>
  );
}
