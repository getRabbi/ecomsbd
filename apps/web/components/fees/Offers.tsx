'use client';

import { PhoneUnlock } from '@/components/fees/PhoneUnlock';
import { count, feesCopy, fillFee, localDigits, offerName, offerRule, taka, type MyOffers } from '@/lib/fees';
import { formatDate } from '@/lib/money';
import { useSession } from '@/lib/session';

/** The offers this shop has, what is left of each, and what they saved so far. */
export function Offers({ mine, onChanged }: { mine: MyOffers; onChanged: () => void }) {
  const { locale } = useSession();
  const c = feesCopy[locale];
  const locked = mine.items.find((item) => item.needs_phone);
  return (
    <div data-testid="my-offers">
      {mine.items.length === 0 ? <p className="card__hint">{c.offersNone}</p> : null}
      {mine.items.map((offer, index) => (
        <div key={`${offer.id}-${index}`} style={{ padding: '8px 0', borderBottom: '1px solid var(--stroke)' }}>
          <strong>{offerName(offer, locale)}</strong>
          <p style={{ margin: '2px 0' }}>{offerRule(offer, locale)}</p>
          <span className="card__hint">
            {[
              fillFee(c.usesLeft, { n: count(offer.uses_left, locale) }),
              offer.left_paisa === null ? null : fillFee(c.leftToSave, { amount: taka(offer.left_paisa, locale) }),
              fillFee(c.until, { date: formatDate(offer.ends_at, { locale }) }),
            ]
              .filter(Boolean)
              .join(' · ')}
          </span>
        </div>
      ))}
      {locked ? <PhoneUnlock offer={locked} onDone={onChanged} /> : null}
      {mine.phone.verified && mine.phone.last2 ? <p className="card__hint">{fillFee(c.phoneDone, { last2: localDigits(mine.phone.last2, locale) })}</p> : null}
      {mine.saved_paisa > 0 ? <p>{fillFee(c.savedSoFar, { amount: taka(mine.saved_paisa, locale) })}</p> : null}
    </div>
  );
}
