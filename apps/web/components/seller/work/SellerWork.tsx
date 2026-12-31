'use client';

import '@/lib/seller-register';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { useEffect } from 'react';

import { HireList } from '@/components/hire/HireList';
import { NetworkGate } from '@/components/network/Access';
import { PageHeader } from '@/components/shell';
import { PageSkeleton } from '@/components/ui';
import { featureOpen } from '@/lib/features';
import { SELLER_TABS, sellerTab } from '@/lib/seller-work';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';

import { Briefs } from './Briefs';
import { Products } from './Products';
import { Requests } from './Requests';
import { Sellers } from './Sellers';

export function SellerWork() {
  const { t } = useSession();
  const { me } = useShop();
  const params = useSearchParams();
  // D9: without paid jobs there is no Jobs tab at all; a shop that has some keeps seeing them.
  const hiring = featureOpen(me, 'direct_hire');
  const jobs = hiring || me?.hires_open === true;
  const tab = sellerTab(params.get('tab'), jobs);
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
        subtitle={t('s.work.sub')}
        actions={
          <>
            <Link className={hiring ? 'btn' : 'btn btn--primary'} href="/creators/deals/new" data-testid="post-listing">
              {t('s.work.post')}
            </Link>
            {hiring ? (
              <Link className="btn btn--primary" href="/creators/explore" data-testid="hires-find">
                {t('s.work.hire')}
              </Link>
            ) : null}
          </>
        }
      />
      <div className="content stack">
        <nav className="tabbar" aria-label={t('s.work.title')} data-testid="work-tabs">
          {SELLER_TABS.filter((key) => jobs || (key !== 'jobs' && key !== 'finished')).map((key) => (
            <Link key={key} href={`/creators/work?tab=${key}`} className="tabbar__tab" aria-current={key === tab ? 'page' : undefined}>
              {t(`s.work.tab.${key}`)}
            </Link>
          ))}
        </nav>
        {tab === 'jobs' || tab === 'finished' ? <HireList /> : null}
        {tab === 'jobs' && featureOpen(me, 'campaigns') ? (
          <section className="stack" id="briefs">
            <h2>{t('s.work.briefs')}</h2>
            <Briefs />
          </section>
        ) : null}
        {tab === 'products' ? (
          <>
            <Products />
            <section className="stack" id="creators">
              <h2>{t('s.work.sellers')}</h2>
              <Sellers />
            </section>
          </>
        ) : null}
        {tab === 'requests' ? <Requests /> : null}
      </div>
    </>
  );
  // Jobs are their own feature; products and requests answer only with creator sales open.
  return jobs && (tab === 'jobs' || tab === 'finished') ? page : <NetworkGate feature="deals" screen="work">{page}</NetworkGate>;
}
