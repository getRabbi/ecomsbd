'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';

import { ErrorState } from '@/components/ui';
import { pct } from '@/lib/fees';
import type { CreatorBalance, RailOperation } from '@/lib/market-money';
import type { AsyncState } from '@/lib/useApi';
import { cardView, methodText, sumsOf, trackSteps, withdrawalsCsv, withdrawalsOf } from '@/lib/withdraw';

import { METHOD_HREF, useCardLine } from './MoneyCard';
import { Holding, Nothing, Panel, Pill, useSums, type PillTone } from './parts';
import { SidePanel } from './SidePanel';
import { MethodMark } from './WithdrawPanel';

const TONE: Record<RailOperation['status'], PillTone> = { REQUESTED: 'brand', PROCESSING: 'brand', SUCCEEDED: 'good', FAILED: 'bad' };
const stateKey = (op: RailOperation) => `wd.state.${op.status === 'REQUESTED' ? 'PROCESSING' : op.status}` as const;

/** The withdrawals tab: the one on its way, when the next opens, where they go, and all of them. */
export function Withdrawals({ balance, method, history, focus }: { balance: CreatorBalance; method: string | null; history: AsyncState<{ items: RailOperation[] }>; focus: boolean }) {
  const { all, open } = withdrawalsOf(history.data?.items);
  const latest = open ?? all[0] ?? null;
  const tracker = useRef<HTMLDivElement>(null);
  const [receipt, setReceipt] = useState<RailOperation | null>(null);
  const ready = history.data !== null;
  useEffect(() => {
    if (focus && ready) tracker.current?.focus();
  }, [focus, ready]);
  return (
    <div className="sf-block">
      {history.error && !history.data ? <ErrorState error={history.error} onRetry={history.reload} /> : null}
      {!history.data && !history.error ? <Holding height={360} /> : null}
      {latest ? (
        <div ref={tracker} tabIndex={-1} className="sf-nofocus">
          <Tracker op={latest} />
        </div>
      ) : null}
      <div className="sf-pair">
        <NextOne balance={balance} method={method} />
        <MethodCard method={method} />
      </div>
      {history.data ? <History all={all} onReceipt={setReceipt} /> : null}
      {receipt ? <Receipt op={receipt} onClose={() => setReceipt(null)} /> : null}
    </div>
  );
}

function Tracker({ op }: { op: RailOperation }) {
  const { t, locale, money, when } = useSums();
  const to = methodText(op.destination, locale) ?? t('wd.yourMethod');
  const { fee, net } = sumsOf(op);
  const steps = trackSteps(op);
  const failed = op.status === 'FAILED';
  return (
    <Panel testId="withdraw-tracker">
      <div className="sf-head sf-head--top">
        <div>
          <h2 className="sf-soft">{failed || op.status === 'SUCCEEDED' ? `${t(stateKey(op))} · ${to}` : t('wd.onWay', { to })}</h2>
          <b className="sf-big">{money(failed ? op.amount_paisa : net)}</b>
          <p className="sf-soft">
            {failed
              ? [t('wd.noFeeTaken'), op.note].filter(Boolean).join('. ')
              : fee > 0
                ? t('wd.less', { amount: money(op.amount_paisa), rate: pct(op.fee_bps ?? 0, locale), fee: money(fee) })
                : t('wd.noFee', { amount: money(op.amount_paisa) })}
          </p>
        </div>
        <Pill tone={TONE[op.status]}>{t(stateKey(op))}</Pill>
      </div>
      <ol className="sf-track">
        {steps.map((step) => (
          <li key={step.key} data-state={step.state} aria-current={step.state === 'now' ? 'step' : undefined}>
            <i aria-hidden="true">
              {step.state === 'done' ? (
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M20 6 9 17l-5-5" />
                </svg>
              ) : null}
            </i>
            <b>{step.state === 'failed' ? t('wd.state.FAILED') : t(`wd.step.${step.key}`)}</b>
            <span>
              {step.at
                ? when(step.at)
                : step.key === 'sending' && step.state === 'now'
                  ? t('wd.step.sending.sub')
                  : step.key === 'received' && !failed
                    ? t('wd.step.received.sub', { to })
                    : ''}
            </span>
          </li>
        ))}
      </ol>
      {op.trx_ref ? <p className="sf-soft">{t('wd.trx', { ref: op.trx_ref })}</p> : null}
    </Panel>
  );
}

function NextOne({ balance, method }: { balance: CreatorBalance; method: string | null }) {
  const { t, fullDay } = useSums();
  const lineOf = useCardLine();
  const view = cardView(balance, method !== null);
  const days = balance.cooldown_days ?? 0;
  const waits = balance.next_payout_at && Date.parse(balance.next_payout_at) > new Date().getTime() ? balance.next_payout_at : null;
  const start = waits ? Date.parse(waits) - days * 86_400_000 : 0;
  const passed = waits ? Math.max(0, Math.min(days, Math.floor((new Date().getTime() - start) / 86_400_000))) : days;
  return (
    <Panel testId="withdraw-next">
      <h2 className="sf-soft">{t('wd.next')}</h2>
      <b className="sf-mid">{waits ? fullDay(waits) : view.state === 'READY' && !balance.paused ? t('wd.nextNow') : lineOf(balance, view.line)}</b>
      {days > 1 && days <= 14 ? <WeekStrip days={days} passed={passed} start={waits ? start : null} /> : null}
      {days > 0 ? <p className="sf-soft">{t('wd.nextHint', { n: days })}</p> : null}
    </Panel>
  );
}

function WeekStrip({ days, passed, start }: { days: number; passed: number; start: number | null }) {
  const { t, locale } = useSums();
  const name = new Intl.DateTimeFormat(locale === 'bn' ? 'bn-BD' : 'en-GB', { weekday: 'short', timeZone: 'Asia/Dhaka' });
  return (
    <div className="sf-week" role="img" aria-label={t('wd.strip', { n: passed, of: days })}>
      {Array.from({ length: days }, (_, i) => (
        <span key={i} data-on={i < passed || undefined}>
          <i />
          {start ? name.format(new Date(start + i * 86_400_000)) : null}
        </span>
      ))}
    </div>
  );
}

function MethodCard({ method }: { method: string | null }) {
  const { t, locale } = useSums();
  return (
    <Panel testId="withdraw-method">
      <div className="sf-method">
        <MethodMark method={method} />
        <span className="sf-grow">
          <b>{method === null ? t('wd.noMethod') : (methodText(method, locale) ?? t('wd.yourMethod'))}</b>
          <span className="sf-soft">{t(method === null ? 'wd.line.NO_METHOD' : 'wd.methodHint')}</span>
        </span>
      </div>
      <Link className="sf-btn sf-btn--wide" href={METHOD_HREF}>
        {t(method === null ? 'wd.act.addMethod' : 'wd.changeMethod')}
      </Link>
    </Panel>
  );
}

function History({ all, onReceipt }: { all: RailOperation[]; onReceipt: (op: RailOperation) => void }) {
  const { t, locale, money, day, dayYear } = useSums();

  function download() {
    const head = (['date', 'amount', 'fee', 'net', 'status', 'note', 'to'] as const).map((key) => t(`wd.col.${key}`));
    const file = new Blob([withdrawalsCsv(all, head, (op) => t(stateKey(op)))], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(file);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'ecomsbd-withdrawals.csv';
    link.click();
    // Freed a moment later: some browsers start reading it after the click returns.
    window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
  }

  return (
    <Panel
      title={t('wd.history')}
      testId="withdraw-history"
      aside={
        all.length ? (
          <button type="button" className="sf-btn" onClick={download}>
            {t('wd.csv')}
          </button>
        ) : null
      }
    >
      {all.length ? (
        <div className="sf-list sf-list--withdrawals" role="table" aria-label={t('wd.history')} lang={locale}>
          <div className="sf-row sf-row--head" role="row">
            {(['date', 'amount', 'fee', 'net', 'status', 'note'] as const).map((key) => (
              <span key={key} role="columnheader">
                {t(`wd.col.${key}`)}
              </span>
            ))}
            <span role="columnheader">
              <span className="sf-hidden">{t('wd.receipt')}</span>
            </span>
          </div>
          {all.map((op) => {
            const { fee, net } = sumsOf(op);
            return (
              <div key={op.id} className="sf-row" role="row">
                <span role="cell" className="sf-c-date" title={dayYear(op.created_at)}>
                  {day(op.created_at)}
                </span>
                <b role="cell" className="sf-c-amount">
                  {money(op.amount_paisa)}
                </b>
                <span role="cell" className="sf-c-fee">
                  {money(fee)}
                </span>
                <span role="cell" className="sf-c-net">
                  <span className="sf-wide">{money(net)}</span>
                  <span className="sf-narrow">{op.status === 'FAILED' ? t('wd.noFeeTaken') : t(op.status === 'SUCCEEDED' ? 'wd.received' : 'wd.receives', { amount: money(net) })}</span>
                </span>
                <span role="cell" className="sf-c-state">
                  <Pill tone={TONE[op.status]}>{t(stateKey(op))}</Pill>
                </span>
                <span role="cell" className="sf-c-note sf-soft">
                  {op.trx_ref ? t('wd.trx', { ref: op.trx_ref }) : op.status === 'FAILED' ? (op.note ?? '') : t('wd.afterSent')}
                </span>
                <span role="cell" className="sf-c-receipt">
                  {op.status === 'SUCCEEDED' ? (
                    <button type="button" className="sf-link" onClick={() => onReceipt(op)} aria-label={`${t('wd.receipt')}, ${dayYear(op.created_at)}`}>
                      {t('wd.receipt')}
                    </button>
                  ) : null}
                </span>
              </div>
            );
          })}
        </div>
      ) : (
        <Nothing title={t('wd.none')} hint={t('wd.noneHint')} />
      )}
    </Panel>
  );
}

/** One withdrawal on paper: the same figures as the row, ready to print or keep as a PDF. */
function Receipt({ op, onClose }: { op: RailOperation; onClose: () => void }) {
  const { t, locale, money, when } = useSums();
  const { fee, net } = sumsOf(op);
  const lines: [string, string][] = [
    [t('wd.askedOn'), when(op.created_at)],
    ...(op.completed_at ? ([[t('wd.sentOn'), when(op.completed_at)]] as [string, string][]) : []),
    [t('wd.col.to'), methodText(op.destination, locale) ?? t('wd.yourMethod')],
    [t('wd.amount'), money(op.amount_paisa)],
    [op.fee_bps ? t('wd.fee', { rate: pct(op.fee_bps, locale) }) : t('wd.feeNone'), money(fee)],
    [t('wd.net'), money(net)],
    ...(op.trx_ref ? ([['TrxID', op.trx_ref]] as [string, string][]) : []),
  ];
  return (
    <SidePanel
      title={t('wd.receiptTitle')}
      onClose={onClose}
      foot={
        <button type="button" className="sf-btn sf-btn--main sf-btn--big" data-focus="" onClick={() => window.print()}>
          {t('wd.print')}
        </button>
      }
    >
      <div className="sf-receipt" data-testid="withdraw-receipt">
        <b>ecomsbd</b>
        <dl className="sf-sums">
          {lines.map(([name, value]) => (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      </div>
    </SidePanel>
  );
}
