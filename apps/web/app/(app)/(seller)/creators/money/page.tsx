'use client';

import Link from 'next/link';

import { FeeInvoicesCard, StatementsCard, WalletCard } from '@/components/market/MoneyViews';
import { PageHeader } from '@/components/shell';
import { Card, ErrorState } from '@/components/ui';
import type { MoneySummary } from '@/lib/market-money';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/**
 * Seller "Creators → Money" (V5 §5.4.7, WP-M4.5): DIRECT weekly statements
 * with Mark paid (TrxID optional) and where to pay, the monthly fee invoices
 * paid by TrxID, the ESCROW wallet when the shop is an escrow pilot, and the
 * way to disputes. Needs `market.money`.
 */
export default function CreatorsMoneyPage() {
  const { t } = useSession();
  const summary = useApi<MoneySummary>('/market/money/summary');
  const data = summary.data;
  return (
    <>
      <PageHeader title={t('nav.payments')} subtitle={t('money.subtitle')} />
      <div className="content">
        {/* D8: network money only; COD stays in the Workstation. */}
        <p className="card__hint" data-testid="payments-cod-line">
          {t('pay.codLine')}{' '}
          <Link href="/money">{t('pay.codLink')}</Link>
        </p>
        {summary.error ? <ErrorState error={summary.error} onRetry={summary.reload} /> : null}
        {data ? (
          <Card>
            <p>{t(`money.mode.${data.settlement_mode}`)}</p>
            {data.overdue ? <p className="card__hint"><strong>{t('money.overdue')}</strong></p> : null}
            <Link className="btn btn--ghost btn--sm" href="/creators/disputes">
              {t('money.disputes')}
            </Link>
          </Card>
        ) : null}
        {data?.wallet ? <WalletCard wallet={data.wallet} onChanged={summary.reload} /> : null}
        {data ? <StatementsCard side="seller" disputesEnabled={data.disputes_enabled} /> : null}
        <FeeInvoicesCard />
      </div>
    </>
  );
}
