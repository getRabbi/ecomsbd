'use client';

import Link from 'next/link';
import { useState } from 'react';

import { PageHeader } from '@/components/shell';
import { Card, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import type { ListingView, MarketSettings } from '@/lib/market';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { featureOpen } from '@/lib/features';
import { useApi } from '@/lib/useApi';

/**
 * The seller's "Creators" section (V5 §5.4.1). Until the shop has joined
 * ecomsbd Network (accepted the marketplace terms) this is the Join card; then
 * an overview of its deals with the way to the next one.
 */
export default function CreatorsOverviewPage() {
  const { t } = useSession();
  const { can, me } = useShop();
  const settings = useApi<MarketSettings>('/market/settings');
  const listings = useApi<{ items: ListingView[] }>(settings.data?.joined ? '/market/listings' : null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function join() {
    if (!settings.data) return;
    setBusy(true);
    setError(null);
    try {
      await api.post('/market/settings/join', { version: settings.data.terms_version });
      settings.reload();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  const counts = (listings.data?.items ?? []).reduce<Record<string, number>>((acc, item) => {
    acc[item.status] = (acc[item.status] ?? 0) + 1;
    return acc;
  }, {});

  return (
    <>
      <PageHeader title={t('nav.creators')} subtitle={t('mkt.creatorsSubtitle')} />
      <div className="content">
        {settings.error ? <ErrorState error={settings.error} onRetry={settings.reload} /> : null}
        {error ? <ErrorState error={error} /> : null}
        {settings.data && !settings.data.joined ? (
          <Card title={t('mkt.join.title')} hint={t('mkt.join.body')}>
            {can('settings.manage') ? (
              <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void join()}>
                {t('mkt.join.accept')}
              </button>
            ) : (
              <p className="card__hint">{t('mkt.join.ownerOnly')}</p>
            )}
          </Card>
        ) : null}
        {settings.data?.joined ? (
          <div className="grid2">
            <Card title={t('mkt.overview.deals')} hint={t('mkt.join.done')}>
              <p>
                {(['ACTIVE', 'PENDING_REVIEW', 'DRAFT', 'PAUSED'] as const)
                  .map((status) => `${t(`mkt.status.${status}`)}: ${counts[status] ?? 0}`)
                  .join(' · ')}
              </p>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <Link className="btn btn--primary" href="/creators/deals/new">
                  {t('mkt.overview.newDeal')}
                </Link>
                <Link className="btn" href="/creators/deals">
                  {t('mkt.overview.deals')}
                </Link>
              </div>
            </Card>
            <Card title={t('deal.seller.title')} hint={t('deal.seller.overview')}>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <Link className="btn" href="/creators/contracts">
                  {t('deal.seller.contracts')}
                </Link>
                <Link className="btn" href="/creators/applications">
                  {t('deal.seller.requests')}
                </Link>
                <Link className="btn" href="/creators/inbox">
                  {t('deal.seller.inbox')}
                </Link>
                <Link className="btn" href="/creators/discover">
                  {t('disc.seller.discover')}
                </Link>
                {featureOpen(me, 'campaigns') && can('hire.manage') ? (
                  <>
                    <Link className="btn btn--primary" href="/creators/explore">
                      {t('hire.ex.link')}
                    </Link>
                    <Link className="btn" href="/creators/campaigns">
                      {t('hire.w.campaigns')}
                    </Link>
                    <Link className="btn" href="/creators/hires">
                      {t('hire.w.hires')}
                    </Link>
                  </>
                ) : null}
              </div>
            </Card>
            <Card title={t('money.overview')} hint={t('money.subtitle')}>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <Link className="btn" href="/creators/money">
                  {t('money.overview')}
                </Link>
                <Link className="btn" href="/creators/disputes">
                  {t('money.disputes')}
                </Link>
                <Link className="btn" href="/creators/reviews">
                  {t('trust.seller.link')}
                </Link>
              </div>
            </Card>
            <Card title={t('mkt.overview.settings')}>
              <Link className="btn" href="/creators/settings">
                {t('mkt.overview.settings')}
              </Link>
            </Card>
          </div>
        ) : null}
      </div>
    </>
  );
}
