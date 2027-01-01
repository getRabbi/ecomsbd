'use client';

// Q-7: the money steps' names; then the screen's own words.
import '@/lib/network-screen-register';
import '@/lib/studio-final-register';
import '@/components/studio/studio.css';
import Link from 'next/link';
import { Suspense, useState } from 'react';

import { StatementsCard } from '@/components/market/MoneyViews';
import { PageHeader } from '@/components/shell';
import { Activity } from '@/components/studio/Activity';
import { Claims } from '@/components/studio/Claims';
import { LinksOrders } from '@/components/studio/LinksOrders';
import { MoneyCard } from '@/components/studio/MoneyCard';
import { MoneySteps } from '@/components/studio/MoneySteps';
import { Holding, useAddress } from '@/components/studio/parts';
import { PaymentHelp } from '@/components/studio/PaymentHelp';
import { Performance } from '@/components/studio/Performance';
import { WithdrawPanel } from '@/components/studio/WithdrawPanel';
import { Withdrawals } from '@/components/studio/Withdrawals';
import { ErrorState } from '@/components/ui';
import { WhenNear } from '@/components/WhenNear';
import { rangeParam } from '@/lib/earnings-chart';
import type { EarningsSummary } from '@/lib/market-deals';
import type { MoneySummary, RailOperation, StatementView } from '@/lib/market-money';
import { useSession } from '@/lib/session';
import { earnTab, stepParam, type EarnTab } from '@/lib/studio-home';
import { useApi } from '@/lib/useApi';

/**
 * Creator earnings (Studio final, D16): the money card, where the money is, what was earned
 * when and by what, and everything that moved. Four more tabs: withdrawals (only while
 * ecomsbd holds the money), links and orders, the shops' statements, claims and disputes.
 *
 * All of it is in the address, so a link, a message or the phone's Back lands on the right
 * part: `?tab=`, `?range=`, `?step=` (Home's money steps show the orders at that step),
 * `?withdraw=1`, `?commission=` (a dispute about that commission).
 *
 * The API decides every sum. Orders show what §3.13 allows and never the customer.
 */
export default function StudioEarningsPage() {
  return (
    <Suspense fallback={null}>
      <Earnings />
    </Suspense>
  );
}

function Earnings() {
  const { t } = useSession();
  const { params, go, open, close } = useAddress();
  const money = useApi<MoneySummary>('/market/money/summary');
  const escrow = money.data?.settlement_mode === 'ESCROW' && money.data.balance ? money.data.balance : null;
  const step = stepParam(params.get('step'));
  // Came by a link with a step: straight to its orders. A press on this page stays in place.
  const [arrived] = useState(step !== null);
  const asked = earnTab(params);
  // Without a balance here there is nothing to withdraw, so that tab is not there either.
  const tab: EarnTab = asked === 'withdrawals' && money.data && !escrow ? 'overview' : asked;
  const tabs: EarnTab[] = ['overview', ...(escrow ? (['withdrawals'] as const) : []), 'links', 'statements', 'claims'];
  const history = useApi<{ items: RailOperation[] }>(escrow && (tab === 'withdrawals' || params.get('withdraw')) ? '/market/rail-operations' : null);
  const method = money.data?.receive_method?.set ? (money.data.receive_method.masked ?? '') : null;

  const show = (next: EarnTab, more: Record<string, string | null> = {}) =>
    go({ tab: next === 'overview' ? null : next, step: null, withdraw: null, commission: null, follow: null, ...more }, 'push');

  return (
    <>
      <PageHeader title={t('nav.studioEarnings')} />
      <div className="content sf-page">
        <nav className="sf-tabs" aria-label={t('nav.studioEarnings')} data-testid="earn-tabs">
          {tabs.map((key) => (
            <button key={key} type="button" aria-current={tab === key ? 'page' : undefined} onClick={() => show(key)}>
              {t(`se.tab.${key}`)}
            </button>
          ))}
        </nav>
        {money.error && !money.data ? <ErrorState error={money.error} onRetry={money.reload} /> : null}
        {tab === 'overview' ? (
          <Overview
            money={money.data}
            range={rangeParam(params.get('range'))}
            onRange={(range) => go({ range }, 'replace')}
            onStep={(next) => show('links', { step: next })}
            onLinks={() => show('links')}
            onWithdraw={() => open('withdraw')}
            onFollow={() => show('withdrawals', { follow: '1' })}
          />
        ) : null}
        {tab === 'withdrawals' && escrow ? <Withdrawals balance={escrow} method={method} history={history} focus={params.get('follow') === '1'} /> : null}
        {tab === 'withdrawals' && !money.data && !money.error ? <Holding height={420} /> : null}
        {tab === 'links' ? (
          <LinksOrders step={step} jump={arrived} onStep={(next) => go({ step: next }, 'replace')} disputes={money.data?.disputes_enabled ?? false} onClaim={() => show('claims')} />
        ) : null}
        {tab === 'statements' ? (
          <>
            {/* While ecomsbd holds the money no shop can forget to send it. */}
            {money.data && !escrow ? <PaymentHelp onClaims={() => show('claims')} /> : null}
            <StatementsCard disputesEnabled={money.data?.disputes_enabled ?? false} />
          </>
        ) : null}
        {tab === 'claims' ? <Claims disputes={money.data?.disputes_enabled} commissionId={params.get('commission')} /> : null}
      </div>
      {params.get('withdraw') && escrow ? (
        <WithdrawPanel
          balance={escrow}
          method={method}
          onClose={() => close('withdraw')}
          onSent={() => {
            money.reload();
            history.reload();
          }}
          onFollow={() => go({ tab: 'withdrawals', withdraw: null, follow: '1' }, 'replace')}
        />
      ) : null}
    </>
  );
}

function Overview({
  money,
  range,
  onRange,
  onStep,
  onLinks,
  onWithdraw,
  onFollow,
}: {
  money: MoneySummary | null;
  range: ReturnType<typeof rangeParam>;
  onRange: (range: ReturnType<typeof rangeParam>) => void;
  onStep: Parameters<typeof MoneySteps>[0]['onStep'];
  onLinks: () => void;
  onWithdraw: () => void;
  onFollow: () => void;
}) {
  const earnings = useApi<EarningsSummary>('/market/earnings/summary');
  // Only while shops pay straight does the card speak of a statement.
  const statements = useApi<{ items: StatementView[] }>(money && money.settlement_mode !== 'ESCROW' ? '/market/statements' : null);
  return (
    <div className="sf-block">
      {earnings.error && !earnings.data ? <ErrorState error={earnings.error} onRetry={earnings.reload} /> : null}
      <div className="sf-pair sf-pair--money">
        {money ? <MoneyCard summary={money} earnings={earnings.data} statements={statements.data?.items} onWithdraw={onWithdraw} onFollow={onFollow} /> : <Holding height={250} />}
        {money && earnings.data ? <MoneySteps earnings={earnings.data} summary={money} onStep={onStep} /> : <Holding height={250} />}
      </div>
      <Performance range={range} onRange={onRange} onLinks={onLinks} />
      <WhenNear fallback={<Holding height={320} />}>
        <Activity />
      </WhenNear>
    </div>
  );
}
