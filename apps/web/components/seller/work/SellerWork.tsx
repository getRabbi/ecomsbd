'use client';

import '@/lib/network-screen-register';
import '@/lib/market-v2-register';
import '@/lib/seller-register';
import '@/components/market-v2/market-v2.css';
import '@/components/studio/studio.css';
import '../seller.css';
import Link from 'next/link';
import { useEffect, useState } from 'react';

import { NetworkGate } from '@/components/network/Access';
import { PageHeader } from '@/components/shell';
import { useAddress, useSums } from '@/components/studio/parts';
import { PageSkeleton } from '@/components/ui';
import { featureOpen } from '@/lib/features';
import type { InviteView } from '@/lib/market-deals';
import type { SellerCounts } from '@/lib/seller-counts';
import { sortJobs, type SellerHire } from '@/lib/seller-jobs';
import { SELLER_TABS, sellerTab, type SellerTab } from '@/lib/seller-work';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

import { Briefs } from './Briefs';
import { InviteForm } from './InviteForm';
import { FinishedJobs, Jobs, ManyAtOnce } from './Jobs';
import { Products } from './Products';
import { Claims, InvitesSent, RequestCards, SentSamples } from './Requests';
import { Sellers } from './Sellers';

/** Work (Work.dc.html, WorkProducts.dc.html): paid jobs on their five steps, products, requests, what is over. */
export function SellerWork() {
  const { t, num } = useSums();
  const { me, can } = useShop();
  const { params, go } = useAddress();
  const [now] = useState(() => Date.now());
  // D9: without paid jobs there is no Jobs tab at all; a shop that has some keeps seeing them.
  const hiring = featureOpen(me, 'direct_hire');
  const selling = featureOpen(me, 'deals');
  const jobs = hiring || me?.hires_open === true;
  const tab = sellerTab(params.get('tab'), jobs);
  const onJobs = tab === 'jobs' || tab === 'finished';
  const hires = useApi<{ items: SellerHire[] }>(me && jobs && onJobs ? '/hires' : null);
  const invites = useApi<{ items: InviteView[] }>(me && selling && !onJobs ? '/market/invites' : null);
  const counts = useApi<SellerCounts>(me && selling && can('market.view') ? '/market/seller/counts' : null);
  const sorted = sortJobs(hires.data?.items ?? [], now);
  const numbers: Partial<Record<SellerTab, number>> = {
    jobs: hires.data ? sorted.running.length : counts.data?.jobs,
    products: counts.data?.live,
    requests: counts.data?.asked,
  };
  // An old link to a list inside a tab (`?show=creators`) opens the tab at that list.
  const show = params.get('show');
  const ready = Boolean(me);
  useEffect(() => {
    if (ready && (show === 'creators' || show === 'briefs')) document.getElementById(show)?.scrollIntoView();
  }, [ready, show]);
  if (!me) return <PageSkeleton />;
  const page = (
    <>
      <PageHeader
        title={t('s.work.title')}
        subtitle={t(tab === 'products' ? 's.work.subProducts' : 's.work.sub')}
        actions={
          <>
            <Link className={`sf-btn ${hiring ? '' : 'sf-btn--main'}`} href="/creators/deals/new" data-testid="post-listing">
              {t('s.work.post')}
            </Link>
            {hiring ? (
              <Link className="sf-btn sf-btn--main sf-wide" href="/creators/explore?goal=SHORT_VIDEO" data-testid="hires-find">
                {t('s.work.hire')}
              </Link>
            ) : null}
          </>
        }
      />
      <div className="content">
        <div className="sf-page sl-work">
          <nav className="sf-tabs sl-tabs" aria-label={t('s.work.title')} data-testid="work-tabs">
            {SELLER_TABS.filter((key) => jobs || (key !== 'jobs' && key !== 'finished')).map((key) => (
              <button key={key} type="button" aria-current={key === tab ? 'page' : undefined} onClick={() => go({ tab: key, show: null, invite: null }, 'push')}>
                {t(`s.work.tab.${key}`)}
                {numbers[key] ? ` (${num(numbers[key])})` : ''}
              </button>
            ))}
          </nav>
          {tab === 'jobs' ? (
            <>
              <Jobs jobs={hires} items={sorted.running} hiring={hiring} />
              {hiring && sorted.running.length ? (
                <Link className="sf-btn sf-btn--soft sf-btn--big sf-narrow" href="/creators/explore?goal=SHORT_VIDEO">
                  {t('s.work.hire')}
                </Link>
              ) : null}
              {featureOpen(me, 'campaigns') ? (
                <div id="briefs">
                  <Briefs />
                </div>
              ) : null}
            </>
          ) : null}
          {tab === 'finished' ? <FinishedJobs jobs={hires} items={sorted.finished} hiring={hiring} /> : null}
          {tab === 'products' ? (
            <>
              <RequestCards quiet />
              <Products />
              <InvitesSent invites={invites} />
              <section className="sf-block" id="creators">
                <h2 className="sl-h2">{t('s.work.sellers')}</h2>
                <Sellers />
              </section>
            </>
          ) : null}
          {tab === 'requests' ? (
            <>
              <RequestCards />
              <Claims />
              <InviteForm onSent={invites.reload} />
              <InvitesSent invites={invites} />
              <SentSamples />
            </>
          ) : null}
          {onJobs || !jobs ? <ManyAtOnce open={featureOpen(me, 'campaigns')} /> : null}
        </div>
      </div>
    </>
  );
  // Jobs are their own feature; products and requests answer only with creator sales open.
  return jobs && onJobs ? page : <NetworkGate feature="deals" screen="work">{page}</NetworkGate>;
}
