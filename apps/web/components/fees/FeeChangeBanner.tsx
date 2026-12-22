'use client';

import Link from 'next/link';

import { fillFee, pct } from '@/lib/fees';
import { formatDate } from '@/lib/money';
import { feeChange, planName, plansCopy, PLANS_HREF } from '@/lib/plans';
import { useSession } from '@/lib/session';
import { parseSiteConfig } from '@/lib/site-config';
import { useApi } from '@/lib/useApi';

/** "From {date} the Free fee is 15 % — Growth keeps it at 7 %": only before that day. */
export function FeeChangeBanner({ inline = false }: { inline?: boolean }) {
  const { locale } = useSession();
  const site = useApi<unknown>('/public/site-config');
  const pricing = site.data ? parseSiteConfig(site.data).pricing : null;
  const free = pricing?.plans.find((plan) => plan.code === 'free')?.seller_fee_bps ?? pricing?.seller_fee_bps;
  const change = pricing && free !== undefined ? feeChange(pricing.next, free, new Date()) : null;
  if (!change) return null;
  const text = fillFee(plansCopy[locale].banner, {
    date: formatDate(change.date, { locale }),
    free: pct(change.freeBps, locale),
    name: planName(change.plan, locale),
    rate: pct(change.plan.seller_fee_bps, locale),
  });
  return (
    <p className={inline ? 'card__hint' : 'notice notice--warn'} data-testid="fee-change-banner">
      {text} {inline ? null : <Link href={PLANS_HREF}>{plansCopy[locale].plansTitle} →</Link>}
    </p>
  );
}
