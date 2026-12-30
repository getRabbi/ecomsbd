'use client';

import Link from 'next/link';

import { Card, Chip, ErrorState } from '@/components/ui';
import { taka } from '@/lib/fees';
import { formatDate } from '@/lib/money';
import { RESULT_PATH, chipText, itemName, onlineCopy, resultHref, stateTone, type OnlinePayment } from '@/lib/online-pay';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/** Rows of online payments; each opens its own page. */
export function OnlineRows({ payments, current }: { payments: OnlinePayment[]; current?: string | null }) {
  const { locale } = useSession();
  return (
    <ul className="onlinepay__rows" data-testid="online-history">
      {payments.map((payment) => (
        <li key={payment.merchant_txn_id}>
          <Link href={resultHref(payment.merchant_txn_id)} aria-current={payment.merchant_txn_id === current ? 'true' : undefined}>
            {itemName(payment, locale)}
          </Link>
          <strong>{taka(payment.amount_paisa, locale)}</strong>
          <span className="card__hint">{formatDate(payment.created_at, { locale })}</span>
          <Chip label={chipText(payment, locale)} tone={stateTone(payment)} />
        </li>
      ))}
    </ul>
  );
}

/**
 * The last online payments: of one kind inside its card, or all of them in a card of their own.
 * Shown whenever there are some, also when paying online is switched off; nothing at all for a
 * shop that never paid online.
 */
export function OnlineHistory({ purpose }: { purpose?: OnlinePayment['purpose'] }) {
  const { locale } = useSession();
  const c = onlineCopy[locale];
  const list = useApi<OnlinePayment[]>('/billing/online');
  if (list.error) return <ErrorState error={list.error} onRetry={list.reload} />;
  const mine = (list.data ?? []).filter((payment) => !purpose || payment.purpose === purpose).slice(0, 5);
  if (!mine.length) return null;
  const rows = (
    <>
      <OnlineRows payments={mine} />
      <Link href={RESULT_PATH} className="card__hint">
        {c.all}
      </Link>
    </>
  );
  if (!purpose) return <Card title={c.history}>{rows}</Card>;
  return (
    <div style={{ marginTop: 18 }}>
      <h3 className="card__title">{c.history}</h3>
      {rows}
    </div>
  );
}
