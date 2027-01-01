'use client';

import '@/lib/market-v2-register';
import '@/lib/seller-register';
import '@/components/market-v2/market-v2.css';
import '@/components/studio/studio.css';
import '../seller.css';
import Link from 'next/link';
import { useState } from 'react';

import { FeeChangeBanner } from '@/components/fees/FeeChangeBanner';
import { DisputesView, WalletCard } from '@/components/market/MoneyViews';
import { SellerChart } from '@/components/seller/SellerChart';
import { PaymentRow } from '@/components/seller/parts';
import { PageHeader } from '@/components/shell';
import { Holding, Nothing, Panel, useAddress, useSums, useTitle } from '@/components/studio/parts';
import { ErrorState, PageSkeleton } from '@/components/ui';
import type { ContractView } from '@/lib/market-deals';
import type { ChartPoint } from '@/lib/seller-chart';
import { blockedBy, blockWords, payState, payTab, PAY_TABS, type PayRow, type SellerPayments } from '@/lib/seller-pay';
import { methodText } from '@/lib/withdraw';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

import { BillCard, Bills } from './Bills';
import { PaidAll, PaidCsv, PaidTable, PayReceipt } from './Paid';
import { chatWith, PayPanel, PayPanelById, STATE_TONE, usePaySay, usePayWhat } from './PayPanel';

/** Payments (Payments.dc.html, PhonePayments.dc.html): what creators are owed, what was paid,
 *  the ecomsbd bill, and what went wrong. The number to pay to shows only in the pay panel. */
export function SellerMoney() {
  const { t, num } = useSums();
  const { me, can } = useShop();
  const { params, go, open, close } = useAddress();
  const tab = payTab(params.get('tab'));
  const paying = params.get('pay');
  const answer = useApi<SellerPayments>(me && can('market.money') ? '/market/seller-payments' : null);
  const [receipt, setReceipt] = useState<PayRow | null>(null);
  if (!me) return <PageSkeleton />;
  const data = answer.data;
  const row = paying && data ? [...data.problems, ...data.to_pay, ...data.lately].find((one) => one.id === paying) : undefined;
  const panel = {
    data,
    onClose: () => close('pay'),
    onNext: (id: string) => go({ pay: id }, 'replace'),
    onReceipt: setReceipt,
    onChanged: answer.reload,
  };
  const numbers = { due: data?.to_pay.length, sent: 0, bills: data?.fee_invoice?.state === 'OPEN' ? 1 : 0, problems: data?.problems.length };
  return (
    <>
      <PageHeader title={t('s.pay.title')} subtitle={t('s.pay.sub')} />
      <div className="content">
        <div className="sf-page sl-money">
          <nav className="sf-tabs sl-tabs" aria-label={t('s.pay.title')} data-testid="payments-tabs">
            {PAY_TABS.map((key) => (
              <button key={key} type="button" aria-current={key === tab ? 'page' : undefined} onClick={() => go({ tab: key === 'due' ? null : key, commission: null }, 'push')}>
                {t(`s.pay.tab.${key}`)}
                {numbers[key] ? ` (${num(numbers[key])})` : ''}
              </button>
            ))}
          </nav>
          {can('market.money') ? null : <Nothing title={t('s.pay.owner')} />}
          {answer.error && !data ? <ErrorState error={answer.error} onRetry={answer.reload} /> : null}
          {tab === 'due' ? (
            data ? (
              <ToPay data={data} open={(id) => open('pay', id)} onChanged={answer.reload} />
            ) : answer.error || !can('market.money') ? null : (
              <Holding height={420} />
            )
          ) : null}
          {tab === 'sent' ? (
            <>
              {data ? <WeeksPaid data={data} className="sf-narrow" /> : null}
              <PaidAll onOpen={(id) => open('pay', id)} />
            </>
          ) : null}
          {tab === 'bills' ? <Bills fee={data?.fee ?? null} /> : null}
          {tab === 'problems' ? <Problems data={data} commission={params.get('commission')} open={(id) => open('pay', id)} /> : null}
          <p className="sf-soft" data-testid="payments-cod-line">
            {t('s.bill.cod')}{' '}
            <Link className="sf-link" href="/money">
              {t('s.bill.codGo')}
            </Link>
          </p>
        </div>
      </div>
      {receipt ? (
        <PayReceipt row={receipt} onClose={() => setReceipt(null)} />
      ) : paying && row ? (
        <PayPanel key={row.id} row={row} {...panel} />
      ) : paying && (data || answer.error) ? (
        <PayPanelById key={paying} id={paying} {...panel} />
      ) : null}
    </>
  );
}

function ToPay({ data, open, onChanged }: { data: SellerPayments; open: (id: string) => void; onChanged: () => void }) {
  const { t, money, dayMonth } = useSums();
  const say = usePaySay();
  const block = blockedBy(data);
  const owed = data.late.amount_paisa + data.due.amount_paisa;
  const nextDue = data.to_pay.filter((row) => row.days_late <= 0);
  const oneDay = new Set(nextDue.map((row) => row.due_at.slice(0, 10))).size <= 1;
  const held = data.settlement_mode === 'ESCROW' ? data.wallet?.reserved_paisa : 0;
  return (
    <>
      <FeeChangeBanner />
      <div className="sl-paytop">
        <section className="sl-owe" aria-label={t('s.pay.tab.due')} data-testid="owe-card">
          <p className="sl-owe__soft">{t('s.pay.owe')}</p>
          <b className="sl-owe__sum">{money(owed)}</b>
          {owed ? (
            <dl>
              {data.late.count ? (
                <div data-late>
                  <dt>{t('s.pay.late', { n: data.late.days_late })}</dt>
                  <dd>{money(data.late.amount_paisa)}</dd>
                </div>
              ) : null}
              {data.due.count && data.due.due_at ? (
                <div>
                  <dt>{t(oneDay ? 's.pay.dueOn' : 's.pay.dueLater', { day: dayMonth(data.due.due_at) })}</dt>
                  <dd>{money(data.due.amount_paisa)}</dd>
                </div>
              ) : null}
            </dl>
          ) : (
            <p className="sl-owe__next">{t('s.pay.on.none', { day: dayMonth(data.next_list_at) })}</p>
          )}
          {held ? (
            <dl>
              <div>
                <dt>{t('s.pay.is.held')}</dt>
                <dd>{money(held)}</dd>
              </div>
            </dl>
          ) : null}
          {held ? <p className="sl-owe__why">{t('s.pay.on.held')}</p> : null}
          {block ? <p className="sl-owe__why sf-wide">{blockWords(block, say)}</p> : null}
        </section>
        <WeeksPaid data={data} className="sf-wide" />
      </div>
      {block ? (
        <p className="sl-stopped sf-narrow" role="note" data-testid="blocked">
          {blockWords(block, say)}
        </p>
      ) : null}
      {data.wallet ? <WalletCard wallet={data.wallet} onChanged={onChanged} /> : null}
      <PayList rows={[...data.problems, ...data.to_pay]} open={open} />
      <BillCard bill={data.fee_invoice} running={data.running} fee={data.fee} />
      {data.lately.length ? (
        <Panel title={t('s.pay.lately')} aside={<PaidCsv />} className="sf-wide">
          <PaidTable rows={data.lately} onOpen={open} />
        </Panel>
      ) : null}
    </>
  );
}

const act = (row: PayRow) => (row.state === 'DUE' ? 's.pay.pay' : row.answer_by ? 's.need.PROBLEM.go' : 's.pay.see');

/** Who to pay or to answer, late first; the first one has the strong button. */
function PayList({ rows, title, open }: { rows: PayRow[]; title?: string; open: (id: string) => void }) {
  const { t, locale, dayMonth } = useSums();
  const what = usePayWhat();
  if (!rows.length) return null;
  const main = rows.find((row) => row.answer_by) ?? rows.find((row) => payState(row) === 'late') ?? rows.find((row) => row.state === 'DUE' && row.creator.pay_to_kind);
  const briefOf = (row: PayRow) => {
    const label = row.days_late > 0 || ['refused', 'nonumber'].includes(payState(row)) ? labelOf(row) : dayMonth(row.due_at);
    return row.creator.pay_to_kind ? `${t(`s.pay.method.${row.creator.pay_to_kind}`)}, ${label}` : label;
  };
  const labelOf = (row: PayRow) => {
    const state = payState(row);
    if (state === 'refused') return t('s.pay.p.refused');
    if (row.days_late > 0) return t('s.pay.late', { n: row.days_late });
    return state === 'nonumber' ? t('s.pay.noNumber') : t('s.pay.dueOn', { day: dayMonth(row.due_at) });
  };
  return (
    <Panel title={title ?? t('s.pay.these')} aside={title ? undefined : <span className="sf-soft sf-wide">{t('s.pay.youSend')}</span>} testId="pay-list">
      <ul className="sl-pays">
        {rows.map((row) => {
          const state = payState(row);
          return (
            <PaymentRow
              key={row.id}
              name={row.creator.name}
              photo={row.creator.avatar_url}
              what={what(row)}
              method={row.creator.pay_to_kind}
              masked={methodText(row.creator.pay_to_masked, locale)}
              state={{ tone: row.days_late > 0 ? 'bad' : STATE_TONE[state], label: labelOf(row) }}
              brief={briefOf(row)}
              paisa={row.amount_paisa}
            >
              {state === 'nonumber' ? (
                <Link className="sf-btn" href={chatWith(row)}>
                  {t('s.pay.ask')}
                </Link>
              ) : (
                <button type="button" className={`sf-btn ${row === main ? 'sf-btn--main' : ''}`} onClick={() => open(row.id)} aria-label={`${t(act(row))}: ${row.creator.name}`} data-testid="pay-open">
                  {t(act(row))}
                </button>
              )}
            </PaymentRow>
          );
        })}
      </ul>
    </Panel>
  );
}

const month = (iso: string) => new Date(iso).toLocaleDateString('en-CA', { timeZone: 'Asia/Dhaka', year: 'numeric', month: '2-digit' });

/** D16: what was marked as paid in each of the last twelve weeks. */
function WeeksPaid({ data, className }: { data: SellerPayments; className: string }) {
  const { t, locale, money, day } = useSums();
  const [now] = useState(() => new Date().toISOString());
  const name = new Intl.DateTimeFormat(locale === 'bn' ? 'bn-BD' : 'en-GB', { timeZone: 'Asia/Dhaka', month: 'long' }).format(new Date(now));
  const points: ChartPoint[] = data.paid.weeks.map((week) => ({
    key: week.start,
    name: t('s.pay.weekOf', { day: day(week.start) }),
    short: day(week.start),
    value: week.amount_paisa,
    soft: month(week.start) !== month(now),
  }));
  return (
    <Panel title={t('s.pay.chart')} className={`sl-weeks ${className}`} testId="weeks-paid">
      {data.paid.total_paisa ? (
        <>
          <p className="sl-weeks__sums">
            <span>
              <b>{money(data.paid.month_paisa)}</b> {t('s.pay.inMonth', { month: name })}
            </span>
            <span>
              <b>{money(data.paid.total_paisa)}</b> {t('s.pay.inWeeks')}
            </span>
          </p>
          <SellerChart points={points} view="bars" label={t('s.pay.chart')} height={196} />
        </>
      ) : (
        <Nothing title={t('s.pay.noneSent')} />
      )}
    </Panel>
  );
}

function Problems({ data, commission, open }: { data: SellerPayments | null; commission: string | null; open: (id: string) => void }) {
  const { t } = useSums();
  const titleOf = useTitle();
  const contracts = useApi<{ items: ContractView[] }>('/market/contracts');
  return (
    <>
      {data?.problems.length ? <PayList rows={data.problems} title={t('s.pay.didNotCome')} open={open} /> : data ? <Nothing title={t('s.pay.noProblems')} hint={t('s.pay.noProblemsHint')} /> : null}
      <DisputesView
        enabled={data?.disputes_enabled}
        commissionId={commission}
        contracts={(contracts.data?.items ?? []).map((one) => ({ id: one.id, label: [titleOf({ title_en: one.listing.title_en ?? null, title_bn: one.listing.title_bn ?? null }), one.counterpart.name].filter(Boolean).join(', ') }))}
      />
    </>
  );
}
