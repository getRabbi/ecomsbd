'use client';

import '@/lib/studio-final-register';
import './studio.css';
import Link from 'next/link';

import type { EarningsSummary } from '@/lib/market-deals';
import { balanceOf, type CreatorBalance, type MoneySummary, type StatementView } from '@/lib/market-money';
import { owedByShops, pipeline, splitDue } from '@/lib/studio-home';
import { cardView, methodText } from '@/lib/withdraw';

import { useSums } from './parts';

export const METHOD_HREF = '/studio/settings?s=receive';
export const VERIFY_HREF = '/studio/settings?s=verification';

/** The sentence of a state, with its sum or date. */
export function useCardLine() {
  const { t, locale, money, fullDay, whenDay } = useSums();
  return (balance: CreatorBalance, line: ReturnType<typeof cardView>['line']): string => {
    const to = methodText(balance.current?.destination, locale) ?? t('wd.yourMethod');
    switch (line) {
      case 'BELOW_MIN':
        return t('wd.line.BELOW_MIN', { amount: money(Math.max(0, balance.min_payout_paisa - balance.available_paisa)) });
      case 'COOLDOWN':
        return t('wd.line.COOLDOWN', { date: balance.next_payout_at ? fullDay(balance.next_payout_at) : '' });
      case 'METHOD_WAIT':
        return t('wd.line.METHOD_WAIT', { date: balance.method_ready_at ? whenDay(balance.method_ready_at) : '' });
      case 'IN_PROGRESS':
        return t('wd.line.IN_PROGRESS', { amount: money(balance.current?.net_paisa ?? balance.payout_pending_paisa), to });
      default:
        return t(`wd.line.${line}`);
    }
  };
}

/**
 * The money cards. The balance: what can be taken out and the one thing to do about it, in
 * eight states. And what shops that pay straight owe, with no button that promises a
 * withdrawal. A creator may have both; their own kind of money stands first.
 */
export function MoneyCard({
  summary,
  earnings,
  statements,
  onWithdraw,
  onFollow,
}: {
  summary: MoneySummary;
  earnings: EarningsSummary | null;
  statements: StatementView[] | undefined;
  onWithdraw: () => void;
  onFollow: () => void;
}) {
  const balance = balanceOf(summary);
  const own = balance !== null && summary.settlement_mode === 'ESCROW';
  const due = !own || owedByShops(earnings).count > 0 ? <DueCard earnings={earnings} statements={statements} /> : null;
  if (!balance) return due;
  return (
    <div className="sf-moneys">
      {own ? null : due}
      <BalanceState balance={balance} first={!own} method={summary.receive_method?.set ? (summary.receive_method.masked ?? '') : null} onWithdraw={onWithdraw} onFollow={onFollow} />
      {own ? due : null}
    </div>
  );
}

/** `first`: nothing of theirs came through a wallet yet, so the card says what would. */
function BalanceState({ balance, first, method, onWithdraw, onFollow }: { balance: CreatorBalance; first: boolean; method: string | null; onWithdraw: () => void; onFollow: () => void }) {
  const { t, locale, money } = useSums();
  const lineOf = useCardLine();
  const view = cardView(balance, method !== null);
  const label =
    view.button === 'opensDays' || view.button === 'opensHours' ? t(`wd.act.${view.button}`, { n: view.n }) : t(`wd.act.${view.button}`);
  const days = balance.cooldown_days ?? 0;
  const failed = view.state === 'FAILED' ? balance.current?.note : null;
  return (
    <section className="sf-money" data-testid="money-card" data-state={view.state}>
      <span className="sf-money__label">{t('wd.available')}</span>
      <b className="sf-money__sum">{money(balance.available_paisa)}</b>
      <p className="sf-money__line">{first ? t('wd.from') : lineOf(balance, view.line)}</p>
      {failed ? <p className="sf-money__soft">{t('wd.why', { why: failed })}</p> : null}
      {view.strip ? (
        <div className="sf-strip" role="img" aria-label={t('wd.strip', { n: view.strip.done, of: view.strip.of })}>
          {Array.from({ length: view.strip.of }, (_, i) => (
            <span key={i} data-on={i < (view.strip?.done ?? 0) || undefined} />
          ))}
        </div>
      ) : null}
      <p className="sf-money__soft">
        {days > 0 ? t('wd.rule', { min: money(balance.min_payout_paisa), n: days }) : t('wd.ruleMin', { min: money(balance.min_payout_paisa) })}
      </p>
      {balance.payout_pending_paisa > 0 && view.state !== 'IN_PROGRESS' ? <p className="sf-money__soft">{t('wd.pending', { amount: money(balance.payout_pending_paisa) })}</p> : null}
      {balance.owed_paisa > 0 ? <p className="sf-money__soft">{t('wd.owed', { amount: money(balance.owed_paisa) })}</p> : null}
      <div className="sf-money__act">
        {view.act === 'method' || view.act === 'verify' ? (
          <Link className="sf-money__btn" href={view.act === 'method' ? METHOD_HREF : VERIFY_HREF}>
            {label}
          </Link>
        ) : (
          <button type="button" className="sf-money__btn" disabled={view.act === null} onClick={view.act === 'follow' ? onFollow : onWithdraw} data-testid="money-act">
            {label}
          </button>
        )}
        {view.again ? (
          <button type="button" className="sf-money__link" onClick={onWithdraw} data-testid="money-again">
            {t('wd.act.again')}
          </button>
        ) : method !== null && view.act !== 'method' ? (
          <Link className="sf-money__link" href={METHOD_HREF}>
            {methodText(method, locale) || t('wd.yourMethod')}
          </Link>
        ) : null}
      </div>
    </section>
  );
}

/** Shops pay the creator themselves: what is due, from whom next, and no withdraw button. */
function DueCard({ earnings, statements }: { earnings: EarningsSummary | null; statements: StatementView[] | undefined }) {
  const { t, money, day, dayMonth } = useSums();
  const all = pipeline(earnings, new Date()).find((step) => step.key === 'due');
  const { ready, listed: due } = splitDue(earnings, all && { ...all, ...owedByShops(earnings) });
  const open = (statements ?? []).filter((row) => row.state === 'OPEN' || row.state === 'OVERDUE');
  const late = open.find((row) => row.state === 'OVERDUE');
  const next = late ?? [...open].sort((a, b) => Date.parse(a.due_at) - Date.parse(b.due_at))[0];
  return (
    <section className="sf-money sf-money--due" data-testid="due-card">
      <span className="sf-money__label">{t('se.due')}</span>
      <b className="sf-money__sum">{money(due.amount_paisa)}</b>
      <p className="sf-money__line">{due.count ? t('se.dueLine', { n: due.count }) : t('se.dueNone')}</p>
      {next?.counterpart ? (
        <p className="sf-money__soft">{late ? t('se.dueLate', { shop: next.counterpart }) : t('se.dueNext', { shop: next.counterpart, date: day(next.due_at) })}</p>
      ) : null}
      {ready?.count && earnings?.next_statement_at ? (
        <p className="sf-money__soft">{t('se.readyLine', { sum: money(ready.amount_paisa), date: dayMonth(earnings.next_statement_at) })}</p>
      ) : null}
      <div className="sf-money__act">
        <Link className="sf-btn" href="/studio/earnings?tab=statements">
          {t('se.seePayments')}
        </Link>
        <Link className="sf-money__link" href="/studio/earnings?tab=statements">
          {t('ph.link')}
        </Link>
      </div>
    </section>
  );
}
