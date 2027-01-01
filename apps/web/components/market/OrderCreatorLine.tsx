'use client';

import Link from 'next/link';

import { Chip } from '@/components/ui';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { featureOpen } from '@/lib/features';
import { useApi } from '@/lib/useApi';

interface OrderAttribution {
  attribution: {
    method: string;
    creator: { name: string; handle: string | null };
    code: string | null;
    locked: boolean;
  } | null;
  commissions: {
    id: string;
    state: string;
    net_to_creator_paisa: number;
    seller_cost_paisa?: number;
    fee_paisa?: number;
    estimate: boolean;
    hold_until: string | null;
    void_reason: string | null;
  }[];
}

const TONE: Record<string, 'good' | 'warn' | 'bad' | 'neutral'> = {
  EARNED: 'good',
  RELEASABLE: 'good',
  VOID: 'neutral',
  PENDING: 'warn',
  TRACKED: 'warn',
};

/**
 * V5 WP-M3.5: the creator an order counts for and the commission line on the
 * order detail (cost to the shop = commission + platform fee; an estimate until
 * the parcel is delivered). Shown only where the market is on. WP-M4.5: a
 * dispute entry point on each commission.
 */
export function OrderCreatorLine({ orderId }: { orderId: string }) {
  const { t, locale } = useSession();
  const { me } = useShop();
  const line = useApi<OrderAttribution>(featureOpen(me, 'deals') ? `/market/orders/${orderId}/attribution` : null);
  const attribution = line.data?.attribution;
  if (!attribution) return null;
  const who = attribution.creator.handle ? `@${attribution.creator.handle}` : attribution.creator.name;
  return (
    <>
      <h3 className="card__title" style={{ marginTop: 14 }}>{t('earn.order.title')}</h3>
      <p className="card__hint">
        {t('earn.order.creator', { who, method: t(`earn.method.${attribution.method}` as 'earn.method.CODE') })}
        {attribution.code ? ` · ${attribution.code}` : ''}
      </p>
      {(line.data?.commissions ?? []).map((row) => (
        <p key={row.id} style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <Chip label={t(`earn.state.${row.state}` as 'earn.state.EARNED')} tone={TONE[row.state] ?? 'neutral'} />
          <span>
            {t(row.estimate ? 'earn.order.costEstimate' : 'earn.order.cost', {
              amount: formatPaisa(row.seller_cost_paisa ?? 0, { locale }),
            })}
          </span>
          {row.void_reason ? <span className="card__hint">{row.void_reason}</span> : null}
          {row.state !== 'VOID' ? (
            <Link className="btn btn--ghost btn--sm" href={`/creators/money?tab=disputes&commission=${row.id}`}>
              {t('dispute.openShort')}
            </Link>
          ) : null}
        </p>
      ))}
    </>
  );
}
