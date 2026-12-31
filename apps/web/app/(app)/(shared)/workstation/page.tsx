'use client';

import { useRouter } from 'next/navigation';
import { useEffect } from 'react';

import { PageHeader } from '@/components/shell';
import { Card, PageSkeleton } from '@/components/ui';
import { feesCopy, fillFee, pct } from '@/lib/fees';
import { workspaceKind } from '@/lib/me';
import { PLAN_PAGE } from '@/lib/plans';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { parseSiteConfig } from '@/lib/site-config';
import { useApi } from '@/lib/useApi';

/**
 * The address of the plan page before the seller's final design: e-mails, notifications and the
 * phone app still link here. A shop goes on to "Plan and fee", with the part of the page it was
 * sent to (`#plans`, `#top-up`); a creator reads that there is nothing to pay.
 */
export default function WorkstationPage() {
  const { locale } = useSession();
  const { current } = useShop();
  const router = useRouter();
  const creator = workspaceKind(current ?? undefined) === 'CREATOR';
  const shop = Boolean(current) && !creator;
  useEffect(() => {
    if (shop) router.replace(`${PLAN_PAGE}${window.location.hash}`);
  }, [shop, router]);
  const site = useApi<unknown>(creator ? '/public/site-config' : null);
  const pricing = site.data ? parseSiteConfig(site.data).pricing : null;
  const payout = pricing?.payout_fee_bps ? pct(pricing.payout_fee_bps, locale) : null;
  const c = feesCopy[locale];
  if (!creator) return <PageSkeleton />;
  return (
    <>
      <PageHeader title={c.title} />
      <div className="content">
        <Card>
          <p>{payout ? fillFee(c.creatorPagePayout, { payout }) : c.creatorPage}</p>
        </Card>
      </div>
    </>
  );
}
