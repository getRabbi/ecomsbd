'use client';

import { releaseDays } from '@/lib/earnings-chart';
import type { EarningsSummary } from '@/lib/market-deals';
import type { MoneySummary } from '@/lib/market-money';
import { owedByShops, paidByShops, pipeline, splitDue, type PipelineKey } from '@/lib/studio-home';

import { stateOf } from '@/lib/withdraw';

import { Panel, useSums } from './parts';

const NEXT = 4;

/** Where the money is, step by step, and the days on which the next of it is free. */
export function MoneySteps({ earnings, summary, onStep }: { earnings: EarningsSummary; summary: MoneySummary; onStep: (step: PipelineKey) => void }) {
  const { t, money, signed, weekday, monthYear, fullDay } = useSums();
  const steps = Object.fromEntries(pipeline(earnings, new Date()).map((step) => [step.key, step])) as Record<PipelineKey, ReturnType<typeof pipeline>[number]>;
  const balance = summary.settlement_mode === 'ESCROW' ? summary.balance : undefined;
  const ready = balance !== undefined && balance !== null && stateOf(balance, Boolean(summary.receive_method?.set)) === 'READY';
  const { ready: eligible, listed } = splitDue(earnings, { ...steps.due, ...(balance ? owedByShops(earnings) : {}) });
  const straight = paidByShops(earnings);
  const boxes: { id?: string; key: PipelineKey; name: string; sum: number; sub: string; now?: boolean }[] = [
    { key: 'way', name: t('se.way'), sum: steps.way.amount_paisa, sub: steps.way.count ? t('se.wayCount', { n: steps.way.count }) : t('se.estimate') },
    { key: 'hold', name: t('se.hold'), sum: steps.hold.amount_paisa, sub: t('se.holdCount', { n: steps.hold.count }) },
    ...(eligible && !balance ? [{ id: 'eligible', key: 'due' as const, name: t('se.ready'), sum: eligible.amount_paisa, sub: t('se.readyCount', { n: eligible.count }) }] : []),
    // Beside a balance: what shops that pay straight owe.
    ...(balance && listed.count ? [{ id: 'owed', key: 'due' as const, name: t('se.due'), sum: listed.amount_paisa, sub: t('se.dueCount', { n: listed.count }) }] : []),
    balance
      ? { key: 'due', name: t('se.available'), sum: balance.available_paisa, sub: ready ? t('wd.ready') : balance.available_paisa > 0 ? t('se.dueCount', { n: steps.due.count - listed.count }) : t('wd.withdrawnNone'), now: true }
      : { key: 'due', name: t('se.due'), sum: listed.amount_paisa, sub: t('se.dueCount', { n: listed.count }), now: true },
    balance && !straight
      ? {
          key: 'paid',
          name: t('wd.withdrawn'),
          sum: balance.paid_total_paisa ?? 0,
          sub: balance.first_payout_at ? t('wd.withdrawnSince', { month: monthYear(balance.first_payout_at) }) : t('wd.withdrawnNone'),
        }
      : { key: 'paid', name: t('se.paid'), sum: balance ? straight + (balance.paid_total_paisa ?? 0) : steps.paid.amount_paisa, sub: t('se.paidCount', { n: steps.paid.count }) },
  ];
  const next = releaseDays(earnings.next_releases).slice(0, NEXT);
  return (
    <Panel title={t('se.steps')} testId="money-steps">
      <div className="sf-steps" data-n={boxes.length}>
        {boxes.map((box) => (
          <button key={box.id ?? box.key} type="button" data-step={box.id ?? box.key} className="sf-step" data-now={box.now || undefined} onClick={() => onStep(box.key)}>
            <span>{box.name}</span>
            <b>{money(box.sum)}</b>
            <span>{box.sub}</span>
          </button>
        ))}
      </div>
      {(!balance || listed.count) && earnings.next_statement_at ? (
        <p className="sf-soft" data-testid="next-list">
          {t('se.nextList', { date: fullDay(earnings.next_statement_at) })}
        </p>
      ) : null}
      {earnings.open_clawbacks_paisa > 0 ? <p className="sf-soft">{t('earn.clawbacks', { amount: money(earnings.open_clawbacks_paisa) })}</p> : null}
      <h3>{t(balance ? 'se.next' : 'se.nextDirect')}</h3>
      {next.length ? (
        <ul className="sf-next">
          {next.map((row) => (
            <li key={row.at}>
              <span>{weekday(row.at)}</span>
              <span>{t('se.nextOrders', { n: row.count })}</span>
              <b>{signed(row.amount_paisa)}</b>
            </li>
          ))}
        </ul>
      ) : (
        <p className="sf-soft">{t('se.nextNone')}</p>
      )}
    </Panel>
  );
}
