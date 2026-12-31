'use client';

import Link from 'next/link';

import { bannerOffer, feesCopy, fillFee, offerName, offerRule, type MyOffers } from '@/lib/fees';
import { formatDate } from '@/lib/money';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/** One line about an offer the shop can use on a deal now. No offer, no box. */
export function OfferBanner({ when = true }: { when?: boolean }) {
  const { locale } = useSession();
  const c = feesCopy[locale];
  const offer = bannerOffer(useApi<MyOffers>(when ? '/promotions/mine' : null).data);
  if (!offer) return null;
  return (
    <div className="notice notice--good" data-testid="offer-banner">
      <p>
        <strong>{offerName(offer, locale)}</strong> · {offerRule(offer, locale)} ({fillFee(c.until, { date: formatDate(offer.ends_at, { locale }) })})
      </p>
      {offer.needs_phone ? (
        <Link className="btn btn--sm" href="/creators/plan">
          {c.verifyPhone}
        </Link>
      ) : null}
    </div>
  );
}
