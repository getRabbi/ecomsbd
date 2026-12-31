'use client';

import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense } from 'react';

import { DisputesView, FeeInvoicesCard, StatementsCard, WalletCard } from '@/components/market/MoneyViews';
import { PageHeader } from '@/components/shell';
import { Card, ErrorState } from '@/components/ui';
import type { StringKey } from '@/lib/i18n';
import type { ContractView } from '@/lib/market-deals';
import { DUE_STATES, HISTORY_STATES, type MoneySummary } from '@/lib/market-money';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

type PaymentsTab = 'due' | 'history' | 'fees' | 'disputes';

const TABS: { key: PaymentsTab; label: StringKey }[] = [
  { key: 'due', label: 'pay.tab.due' },
  { key: 'history', label: 'pay.tab.history' },
  { key: 'fees', label: 'pay.tab.fees' },
  { key: 'disputes', label: 'pay.tab.disputes' },
];

function paymentsTab(value: string | null): PaymentsTab {
  return TABS.some((tab) => tab.key === value) ? (value as PaymentsTab) : 'due';
}

/**
 * Payments (D8, R2 F4): network money only, in four tabs. "Due now" is the weekly
 * statements the shop still pays, with each creator's orders and where to pay;
 * "Mark as paid" asks how and the reference. "History" is paid, settled and disputed
 * statements; "Fees" the monthly ecomsbd invoices; "Disputes" the shop's disputes.
 * COD stays in the Workstation.
 */
export default function CreatorsMoneyPage() {
  return (
    <Suspense fallback={null}>
      <Payments />
    </Suspense>
  );
}

function Payments() {
  const { t } = useSession();
  const params = useSearchParams();
  const tab = paymentsTab(params.get('tab'));
  const summary = useApi<MoneySummary>('/market/money/summary');
  const contracts = useApi<{ items: ContractView[] }>(tab === 'disputes' ? '/market/contracts' : null);
  const data = summary.data;
  const disputesEnabled = data?.disputes_enabled ?? false;
  return (
    <>
      <PageHeader title={t('nav.payments')} subtitle={t('money.creatorsSubtitle')} />
      <div className="content">
        <nav className="tabbar" aria-label={t('nav.payments')} data-testid="payments-tabs">
          {TABS.map((item) => (
            <Link
              key={item.key}
              href={item.key === 'due' ? '/creators/money' : `/creators/money?tab=${item.key}`}
              className="tabbar__tab"
              aria-current={item.key === tab ? 'page' : undefined}
              aria-selected={item.key === tab}
            >
              {t(item.label)}
            </Link>
          ))}
        </nav>
        {/* S5: one gap between the cards (they touched); the COD note last, not above the tabs. */}
        <div className="stack">
          {summary.error ? <ErrorState error={summary.error} onRetry={summary.reload} /> : null}
          {tab === 'due' ? (
            <>
              {data ? (
                <Card>
                  <p>{t(`money.mode.${data.settlement_mode}`)}</p>
                  {data.overdue ? (
                    <p className="card__hint">
                      <strong>{t('money.overdue')}</strong>
                    </p>
                  ) : null}
                </Card>
              ) : null}
              {data?.wallet ? <WalletCard wallet={data.wallet} onChanged={summary.reload} /> : null}
              <StatementsCard
                side="seller"
                disputesEnabled={disputesEnabled}
                states={DUE_STATES}
                title="money.dueTitle"
                empty="money.dueEmpty"
                expanded
              />
            </>
          ) : null}
          {tab === 'history' ? (
            <StatementsCard
              side="seller"
              disputesEnabled={disputesEnabled}
              states={HISTORY_STATES}
              title="money.historyTitle"
              empty="money.historyEmpty"
            />
          ) : null}
          {tab === 'fees' ? <FeeInvoicesCard /> : null}
          {tab === 'disputes' ? (
            <DisputesView
              enabled={disputesEnabled}
              commissionId={params.get('commission')}
              contracts={(contracts.data?.items ?? []).map((c) => ({
                id: c.id,
                label: `${c.listing.title_en ?? c.id} · ${c.counterpart.name ?? ''}`,
              }))}
            />
          ) : null}
          <p className="card__hint" data-testid="payments-cod-line">
            {t('pay.codLine')}{' '}
            <Link href="/money">{t('pay.codLink')}</Link>
          </p>
        </div>
      </div>
    </>
  );
}
