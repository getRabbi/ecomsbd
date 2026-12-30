'use client';

import { useEffect, useRef, useState, type FormEvent } from 'react';

import { OnlineCheckout } from '@/components/fees/OnlineCheckout';
import { OnlineHistory } from '@/components/fees/OnlineHistory';
import { SlideToConfirm } from '@/components/glass/SlideToConfirm';
import { Card, Chip, EmptyState, ErrorState, LoadingBlock, Row } from '@/components/ui';
import { api, upload } from '@/lib/api';
import type { StringKey } from '@/lib/i18n';
import {
  canConfirm,
  canMarkPaid,
  disputeOpen,
  feeChanged,
  paidLine,
  paidRef,
  PAY_METHODS,
  needsAnswer,
  payToLine,
  requestKey,
  statementTone,
  takaToPaisa,
  withdrawalBody,
  withdrawalOf,
  type CreatorBalance,
  type DisputeKind,
  type DisputeView,
  type FeeInvoice,
  type FeeInvoices,
  type PayMethod,
  type RailOperation,
  type ReceiveMethod,
  type SellerWallet,
  type StatementDetail,
  type StatementState,
  type StatementView,
  type Withdrawal,
} from '@/lib/market-money';
import { feesCopy, pct } from '@/lib/fees';
import { formatPaisa } from '@/lib/money';
import { onlineCopy } from '@/lib/online-pay';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

type Side = 'seller' | 'creator';

function useMoney() {
  const { t, locale } = useSession();
  return {
    t,
    locale,
    money: (paisa: number) => formatPaisa(paisa, { locale }),
    date: (iso: string | null) =>
      iso ? new Date(iso).toLocaleDateString(locale === 'bn' ? 'bn-BD' : 'en-GB') : '',
  };
}

const row = { borderTop: '1px solid var(--stroke)', padding: '8px 0' } as const;
const line = { display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' } as const;

/**
 * Weekly statements (DIRECT, §3.9). The seller sees where to pay (the creator's
 * receive number, on its own unpaid statements only) and taps Mark paid; the
 * creator taps Received or Not received (which opens a NON_PAYMENT dispute).
 */
export function StatementsCard({
  side,
  disputesEnabled,
  states,
  title,
  empty,
  expanded = false,
}: {
  side: Side;
  disputesEnabled: boolean;
  /** R2 F4: only these states (Payments' "Due now" and "History" tabs). */
  states?: readonly StatementState[];
  title?: StringKey;
  empty?: StringKey;
  /** Show each statement's lines (orders per creator) without a tap. */
  expanded?: boolean;
}) {
  const { t, money, date } = useMoney();
  const list = useApi<{ items: StatementView[] }>('/market/statements');
  const [open, setOpen] = useState<string | null>(null);
  const items = (list.data?.items ?? []).filter((item) => !states || states.includes(item.state));
  return (
    <Card title={t(title ?? (side === 'seller' ? 'money.statements' : 'money.creator.statements'))}>
      {list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : null}
      {!list.data && !list.error ? <LoadingBlock rows={2} columns={3} /> : null}
      {list.data && items.length === 0 ? (
        <EmptyState icon="money" title={t(empty ?? (side === 'seller' ? 'money.statementsEmpty' : 'money.creator.statementsEmpty'))} />
      ) : null}
      {items.map((item) => (
        <div key={item.id} style={row}>
          <div style={line}>
            <strong>{money(item.amount_paisa)}</strong>
            <span className="card__hint">
              {item.counterpart} · {t('money.period', { date: date(item.period_end) })}
              {item.state === 'OPEN' || item.state === 'OVERDUE' ? ` · ${t('money.due', { date: date(item.due_at) })}` : ''}
            </span>
            <Chip label={t(`money.state.${item.state}` as StringKey)} tone={statementTone(item.state)} />
            {item.settled_reason === 'AUTO_CONFIRMED' || item.settled_reason === 'NOTHING_DUE' ? (
              <span className="card__hint">{t(`money.settled.${item.settled_reason}` as StringKey)}</span>
            ) : null}
            {expanded || needsAnswer(side, item.state) ? null : (
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => setOpen(open === item.id ? null : item.id)}>
                {t('earn.why')}
              </button>
            )}
          </div>
          {open === item.id || expanded || needsAnswer(side, item.state) ? (
            <StatementDetailView id={item.id} side={side} disputesEnabled={disputesEnabled} onChanged={list.reload} />
          ) : null}
        </div>
      ))}
    </Card>
  );
}

function StatementDetailView({
  id,
  side,
  disputesEnabled,
  onChanged,
}: {
  id: string;
  side: Side;
  disputesEnabled: boolean;
  onChanged: () => void;
}) {
  const { t, money } = useMoney();
  const detail = useApi<StatementDetail>(`/market/statements/${id}`);
  const [trx, setTrx] = useState('');
  // R2 F4: "Mark as paid" asks how and the reference; both go in the statement's TrxID
  // (40 characters), which the creator sees.
  const [method, setMethod] = useState<PayMethod | ''>('');
  const [why, setWhy] = useState('');
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const data = detail.data;

  async function act(path: string, body?: unknown) {
    setBusy(true);
    setError(null);
    try {
      await api.post(path, body);
      detail.reload();
      onChanged();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  if (detail.error) return <ErrorState error={detail.error} onRetry={detail.reload} />;
  if (!data) return null;
  return (
    <div className="card__hint" style={{ display: 'grid', gap: 6, paddingTop: 6 }}>
      {error ? <ErrorState error={error} /> : null}
      <span>
        {t('money.gross')}: {money(data.gross_paisa)}
        {data.credit_paisa ? ` · ${t('money.credit')}: ${money(data.credit_paisa)}` : ''}
        {data.clawback_paisa ? ` · ${t('money.clawback')}: −${money(data.clawback_paisa)}` : ''}
        {side === 'seller' && data.fee_paisa ? ` · ${t('money.fee')}: ${money(data.fee_paisa)}` : ''}
      </span>
      {data.payout_note ? (
        <span data-testid="statement-shop-note" style={{ whiteSpace: 'pre-line' }}>
          {t('money.shopNote')}: {data.payout_note}
        </span>
      ) : null}
      <span>
        {t('money.orders')}: {data.commissions.map((c) => `${c.order_number ?? '—'} (${money(c.net_to_creator_paisa)})`).join(', ')}
      </span>
      {side === 'seller' && canMarkPaid(data.state) ? (
        <>
          <span>
            {t('money.payTo')}: <strong>{data.pay_to ? payToLine(data.pay_to) : t('money.payToMissing')}</strong>
          </span>
          <div style={line}>
            <select className="input" value={method} aria-label={t('money.payMethod')} onChange={(event) => setMethod(event.target.value as PayMethod | '')} data-testid="statement-pay-method">
              <option value="">{t('money.payMethod')}</option>
              {PAY_METHODS.map((value) => (
                <option key={value} value={value}>
                  {t(`money.payMethod.${value}` as StringKey)}
                </option>
              ))}
            </select>
            <input className="input" maxLength={30} placeholder={t('money.trxRef')} aria-label={t('money.trxRef')} value={trx} onChange={(event) => setTrx(event.target.value)} />
            {/* P6: money leaving the seller: slide (or press twice) to confirm. */}
            <SlideToConfirm
              label={t('money.markPaid')}
              confirmLabel={t('money.markPaidConfirm')}
              pendingLabel={t('money.markPaidPending')}
              successLabel={t('money.markPaidDone')}
              disabled={busy || !method}
              testId="statement-mark-paid"
              onConfirm={async () => {
                setError(null);
                try {
                  await api.post(`/market/statements/${id}/mark-paid`, { trx_ref: paidRef(method, trx) });
                  detail.reload();
                  onChanged();
                } catch (caught) {
                  setError(caught);
                  throw caught;
                }
              }}
            />
          </div>
        </>
      ) : null}
      {side === 'creator' && canConfirm(data.state) ? (
        <div style={{ display: 'grid', gap: 6, maxWidth: 480 }}>
          <div style={line}>
            <button type="button" className="btn btn--primary btn--sm" disabled={busy} onClick={() => void act(`/market/statements/${id}/received`)}>
              {t('money.markReceived')}
            </button>
            {disputesEnabled ? (
              <>
                <input className="input" maxLength={1000} placeholder={t('money.notReceivedWhy')} aria-label={t('money.notReceivedWhy')} value={why} onChange={(event) => setWhy(event.target.value)} />
                <button type="button" className="btn btn--sm" disabled={busy || why.trim().length < 3} onClick={() => void act(`/market/statements/${id}/not-received`, { summary: why.trim() })}>
                  {t('money.notReceived')}
                </button>
              </>
            ) : null}
          </div>
        </div>
      ) : null}
      {data.trx_ref ? <span>{paidLine(data.trx_ref)}</span> : null}
    </div>
  );
}

/** DIRECT: the monthly platform fee, paid online or by bKash / Nagad TrxID (purpose MARKET_FEE). */
export function FeeInvoicesCard() {
  const { t, locale, money, date } = useMoney();
  const list = useApi<FeeInvoices>('/market/fee-invoices');
  const online = list.data?.online?.available ? list.data.online : null;
  // An older API does not say: then the form is there, as it always was.
  const byTrx = list.data?.manual?.available !== false;
  const o = onlineCopy[locale];
  const [paying, setPaying] = useState<string | null>(null);
  const [form, setForm] = useState({ method: 'BKASH', payer_number: '', trx_id: '' });
  const [error, setError] = useState<unknown>(null);

  async function pay(event: FormEvent, id: string) {
    event.preventDefault();
    setError(null);
    try {
      await api.post(`/market/fee-invoices/${id}/pay`, form);
      setPaying(null);
      setForm({ ...form, trx_id: '' });
      list.reload();
    } catch (caught) {
      setError(caught);
    }
  }

  const trxForm = (invoice: FeeInvoice) => (
    <form onSubmit={(event) => void pay(event, invoice.id)} style={{ display: 'grid', gap: 6, maxWidth: 420, paddingTop: 6 }}>
      <select className="select" aria-label={t('money.fee.method')} value={form.method} onChange={(event) => setForm({ ...form, method: event.target.value })}>
        <option value="BKASH">bKash</option>
        <option value="NAGAD">Nagad</option>
      </select>
      <input className="input" required inputMode="tel" maxLength={20} placeholder={t('money.fee.payer')} aria-label={t('money.fee.payer')} value={form.payer_number} onChange={(event) => setForm({ ...form, payer_number: event.target.value })} />
      <input className="input" required maxLength={40} placeholder={t('money.fee.trx')} aria-label={t('money.fee.trx')} value={form.trx_id} onChange={(event) => setForm({ ...form, trx_id: event.target.value })} />
      <div>
        <button className="btn btn--primary btn--sm" type="submit">
          {t('money.fee.send')}
        </button>
      </div>
    </form>
  );

  return (
    <Card title={t('money.fees')}>
      {list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : null}
      {error ? <ErrorState error={error} /> : null}
      {list.data && list.data.items.length === 0 ? <EmptyState icon="money" title={t('money.feesEmpty')} /> : null}
      {(list.data?.items ?? []).map((invoice) => (
        <div key={invoice.id} style={row}>
          <div style={line}>
            <strong>{money(invoice.amount_paisa)}</strong>
            <span className="card__hint">
              {t('money.fee.month', { month: invoice.month })}
              {invoice.state === 'OPEN' ? ` · ${t('money.due', { date: date(invoice.due_at) })}` : ''}
            </span>
            <Chip label={t(`money.fee.state.${invoice.state}` as StringKey)} tone={invoice.state === 'PAID' ? 'good' : 'warn'} />
            {invoice.state === 'OPEN' && (online || byTrx) ? (
              <button type="button" className="btn btn--sm" aria-expanded={paying === invoice.id} onClick={() => setPaying(paying === invoice.id ? null : invoice.id)}>
                {online ? o.open : t('money.fee.pay')}
              </button>
            ) : null}
          </div>
          {invoice.credits_paisa ? (
            <span className="card__hint">
              {feesCopy[locale].feeOfOrders} {money(invoice.fees_paisa)} · {feesCopy[locale].credits} −{money(invoice.credits_paisa)} · {feesCopy[locale].toPay}{' '}
              {money(invoice.amount_paisa)}
            </span>
          ) : null}
          {paying === invoice.id ? (
            <>
              {online ? (
                <OnlineCheckout purchase={{ invoice_id: invoice.id }} item={t('money.fee.month', { month: invoice.month })} totalPaisa={invoice.amount_paisa} offer={online} />
              ) : null}
              {online && byTrx ? (
                <details className="onlinepay__other">
                  <summary>{o.orManual}</summary>
                  {trxForm(invoice)}
                </details>
              ) : null}
              {!online && byTrx ? trxForm(invoice) : null}
            </>
          ) : null}
        </div>
      ))}
      <OnlineHistory purpose="MARKET_FEE" />
    </Card>
  );
}

/** ESCROW: the seller's wallet (deposit, refund, history). */
export function WalletCard({ wallet, onChanged }: { wallet: SellerWallet; onChanged: () => void }) {
  const { t, money } = useMoney();
  const history = useApi<{ items: RailOperation[] }>('/market/rail-operations');
  const [amount, setAmount] = useState('');
  const [error, setError] = useState<unknown>(null);
  const paisa = takaToPaisa(amount);

  async function move(path: string, prefix: string) {
    if (paisa === null) return;
    setError(null);
    try {
      const op = await api.post<RailOperation>(path, { amount_paisa: paisa, request_key: requestKey(prefix) });
      if (op.redirect_url && op.status !== 'SUCCEEDED' && op.redirect_url.startsWith('https://')) {
        window.open(op.redirect_url, '_blank', 'noopener');
      }
      setAmount('');
      history.reload();
      onChanged();
    } catch (caught) {
      setError(caught);
    }
  }

  return (
    <Card title={t('money.wallet')}>
      {error ? <ErrorState error={error} /> : null}
      <p style={{ fontSize: 22, margin: 0 }}>{t('money.wallet.balance', { amount: money(wallet.wallet_paisa) })}</p>
      <p className="card__hint">{t('money.wallet.reserved', { amount: money(wallet.reserved_paisa) })}</p>
      {wallet.funding_needed_paisa > 0 ? (
        <p className="card__hint">{t('money.wallet.needed', { amount: money(wallet.funding_needed_paisa) })}</p>
      ) : null}
      <div style={line}>
        <input className="input" inputMode="decimal" placeholder={t('money.wallet.amount')} aria-label={t('money.wallet.amount')} value={amount} onChange={(event) => setAmount(event.target.value)} />
        <button type="button" className="btn btn--primary btn--sm" disabled={paisa === null} onClick={() => void move('/market/deposits', 'dep')}>
          {t('money.wallet.deposit')}
        </button>
        <button type="button" className="btn btn--sm" disabled={paisa === null} onClick={() => void move('/market/wallet/refunds', 'ref')}>
          {t('money.wallet.refund')}
        </button>
      </div>
      <Operations items={history.data?.items} />
    </Card>
  );
}

/** Deposits, refunds and withdrawals; a withdrawal with a fee says what was sent. */
function Operations({ items, title }: { items: RailOperation[] | undefined; title?: string }) {
  const { t, money, date } = useMoney();
  if (!items?.length) return null;
  return (
    <>
      {title ? <h3 className="card__hint" style={{ marginTop: 16 }}>{title}</h3> : null}
      <ul className="card__hint" aria-label={title}>
        {items.map((op) => (
          <li key={op.id}>
            {t(`money.op.${op.kind}` as StringKey)} · {money(op.amount_paisa)}
            {/* A failed one took no fee: all of it is back in the balance. */}
            {op.fee_paisa && op.status !== 'FAILED' ? ` (${t('money.payout.split', { fee: money(op.fee_paisa), net: money(op.net_paisa ?? op.amount_paisa) })})` : ''} ·{' '}
            {t(`money.op.${op.status}` as StringKey)} · {date(op.created_at)}
          </li>
        ))}
      </ul>
    </>
  );
}

/** The creator's receive method (asked at the first earning, §5.3.1). */
export function ReceiveMethodCard({ current, onSaved }: { current: ReceiveMethod | undefined; onSaved: () => void }) {
  const { t } = useMoney();
  const [form, setForm] = useState({ kind: 'BKASH', number: '', bank_name: '', account_name: '', account_number: '', branch: '' });
  const [error, setError] = useState<unknown>(null);
  const [editing, setEditing] = useState(false);

  async function save(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      const body = form.kind === 'BANK'
        ? { kind: 'BANK', bank_name: form.bank_name, account_name: form.account_name, account_number: form.account_number, branch: form.branch || null }
        : { kind: form.kind, number: form.number };
      await api.put('/market/creator/receive-method', body);
      setEditing(false);
      onSaved();
    } catch (caught) {
      setError(caught);
    }
  }

  const show = editing || !current?.set;
  return (
    <Card title={t('money.receive.title')} hint={t('money.receive.hint')}>
      {error ? <ErrorState error={error} /> : null}
      {current?.set ? <p>{t('money.receive.current', { masked: current.masked ?? '' })}</p> : <p className="card__hint">{t('money.receive.missing')}</p>}
      {show ? (
        <form onSubmit={(event) => void save(event)} style={{ display: 'grid', gap: 6, maxWidth: 420 }}>
          <select className="select" aria-label={t('money.receive.kind')} value={form.kind} onChange={(event) => setForm({ ...form, kind: event.target.value })}>
            <option value="BKASH">bKash</option>
            <option value="NAGAD">Nagad</option>
            <option value="BANK">{t('money.receive.bank')}</option>
          </select>
          {form.kind === 'BANK' ? (
            <>
              <input className="input" required maxLength={80} placeholder={t('money.receive.bank')} aria-label={t('money.receive.bank')} value={form.bank_name} onChange={(event) => setForm({ ...form, bank_name: event.target.value })} />
              <input className="input" required maxLength={80} placeholder={t('money.receive.accountName')} aria-label={t('money.receive.accountName')} value={form.account_name} onChange={(event) => setForm({ ...form, account_name: event.target.value })} />
              <input className="input" required inputMode="numeric" maxLength={30} placeholder={t('money.receive.accountNumber')} aria-label={t('money.receive.accountNumber')} value={form.account_number} onChange={(event) => setForm({ ...form, account_number: event.target.value })} />
              <input className="input" maxLength={80} placeholder={t('money.receive.branch')} aria-label={t('money.receive.branch')} value={form.branch} onChange={(event) => setForm({ ...form, branch: event.target.value })} />
            </>
          ) : (
            <input className="input" required inputMode="tel" maxLength={20} placeholder={t('money.receive.number')} aria-label={t('money.receive.number')} value={form.number} onChange={(event) => setForm({ ...form, number: event.target.value })} />
          )}
          <div>
            <button className="btn btn--primary btn--sm" type="submit">
              {t('money.receive.save')}
            </button>
          </div>
        </form>
      ) : (
        <button type="button" className="btn btn--sm" onClick={() => setEditing(true)}>
          {t('money.receive.change')}
        </button>
      )}
    </Card>
  );
}

/**
 * ESCROW: the creator's balance and "Withdraw all" (≥ the minimum). With a withdrawal fee
 * the sums are shown first and only what was shown is sent; a fee that changed meanwhile
 * brings the new sums and sends nothing.
 */
export function BalanceCard({ balance, onChanged }: { balance: CreatorBalance; onChanged: () => void }) {
  const { t, money, locale } = useMoney();
  const history = useApi<{ items: RailOperation[] }>('/market/rail-operations');
  const [asked, setAsked] = useState<Withdrawal | null>(null);
  const [changed, setChanged] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const sums = useRef<HTMLDivElement>(null);
  const today = withdrawalOf(balance, '');
  const confirming = asked !== null && (asked.bps > 0 || changed);

  useEffect(() => {
    if (confirming) sums.current?.focus();
  }, [confirming, changed]);

  async function send(next: Withdrawal) {
    setAsked(next);
    setBusy(true);
    setError(null);
    try {
      await api.post('/market/payout-requests', withdrawalBody(next));
      close();
      history.reload();
      onChanged();
    } catch (caught) {
      const fresh = feeChanged(caught, next);
      if (fresh) {
        setAsked(fresh);
        setChanged(true);
      } else setError(caught);
    } finally {
      setBusy(false);
    }
  }
  function close() {
    setAsked(null);
    setChanged(false);
    setError(null);
  }
  function withdraw() {
    if (today.bps > 0) return setAsked({ ...today, key: requestKey('pay') });
    // No fee, no step to confirm: a second try after a lost answer is the same request.
    void send(asked?.amount === today.amount ? asked : { ...today, key: requestKey('pay') });
  }

  return (
    <Card title={t('money.balance.title')} hint={t('money.balance.min', { amount: money(balance.min_payout_paisa) })}>
      {error ? <ErrorState error={error} /> : null}
      <p style={{ fontSize: 22, margin: 0 }}>{t('money.balance.available', { amount: money(balance.available_paisa) })}</p>
      {balance.payout_pending_paisa ? <p className="card__hint">{t('money.balance.pending', { amount: money(balance.payout_pending_paisa) })}</p> : null}
      {balance.owed_paisa ? <p className="card__hint">{t('money.balance.owed', { amount: money(balance.owed_paisa) })}</p> : null}
      {today.bps > 0 ? <p className="card__hint">{t('money.balance.fee', { rate: pct(today.bps, locale) })}</p> : null}
      {confirming ? (
        <div ref={sums} tabIndex={-1} role="group" aria-label={t('money.balance.withdraw')} data-testid="withdraw-confirm">
          {changed ? (
            <p className="notice notice--warn" role="alert">
              {t('money.payout.changed')}
            </p>
          ) : null}
          <Row label={t('money.payout.amount')} value={money(asked.amount)} />
          <Row label={t('money.payout.fee', { rate: pct(asked.bps, locale) })} value={money(asked.fee)} />
          <Row label={<strong>{t('money.payout.net')}</strong>} value={<strong>{money(asked.net)}</strong>} />
          <div style={{ ...line, marginTop: 12 }}>
            <button type="button" className="btn btn--primary btn--sm" disabled={busy} onClick={() => void send(asked)}>
              {t('money.payout.send', { amount: money(asked.amount) })}
            </button>
            <button type="button" className="btn btn--sm" disabled={busy} onClick={close}>
              {t('common.cancel')}
            </button>
          </div>
        </div>
      ) : (
        <button type="button" className="btn btn--primary btn--sm" disabled={busy || balance.available_paisa < balance.min_payout_paisa} onClick={withdraw}>
          {t('money.balance.withdraw')}
        </button>
      )}
      <Operations items={history.data?.items} title={t('money.balance.history')} />
    </Card>
  );
}

/**
 * Disputes for either side (§3.11): the list, opening one (about a commission
 * or a contract), and each dispute's thread with answer / withdraw / escalate
 * and evidence images.
 */
export function DisputesView({
  enabled,
  commissionId,
  contracts,
}: {
  /** Unknown until the money summary answers: nothing is said about opening one yet. */
  enabled: boolean | undefined;
  commissionId?: string | null;
  contracts: { id: string; label: string }[];
}) {
  const { t, date, money } = useMoney();
  const list = useApi<{ items: DisputeView[] }>('/market/disputes');
  const [selected, setSelected] = useState<string | null>(null);
  const [form, setForm] = useState<{ kind: DisputeKind; summary: string; contract_id: string }>({
    kind: commissionId ? 'COMMISSION_AMOUNT' : 'CONTENT_BREACH',
    summary: '',
    contract_id: '',
  });
  const [error, setError] = useState<unknown>(null);
  const aboutCommission = form.kind === 'ATTRIBUTION' || form.kind === 'COMMISSION_AMOUNT';

  async function openDispute(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      const created = await api.post<DisputeView>('/market/disputes', {
        kind: form.kind,
        summary: form.summary.trim(),
        commission_id: aboutCommission ? commissionId : null,
        contract_id: aboutCommission ? null : form.contract_id || contracts[0]?.id,
      });
      setForm({ ...form, summary: '' });
      setSelected(created.id);
      list.reload();
    } catch (caught) {
      setError(caught);
    }
  }

  return (
    <>
      {enabled ? (
        <Card title={t('dispute.open')} hint={t('dispute.limit')}>
          {error ? <ErrorState error={error} /> : null}
          <form onSubmit={(event) => void openDispute(event)} style={{ display: 'grid', gap: 8, maxWidth: 480 }}>
            <select className="select" aria-label={t('dispute.about')} value={form.kind} onChange={(event) => setForm({ ...form, kind: event.target.value as DisputeKind })}>
              {(commissionId ? (['ATTRIBUTION', 'COMMISSION_AMOUNT'] as const) : []).map((kind) => (
                <option key={kind} value={kind}>{t(`dispute.kind.${kind}`)}</option>
              ))}
              {(['CONTENT_BREACH', 'FRAUD'] as const).map((kind) => (
                <option key={kind} value={kind}>{t(`dispute.kind.${kind}`)}</option>
              ))}
            </select>
            {!aboutCommission ? (
              <select className="select" aria-label={t('deal.seller.inviteDeal')} value={form.contract_id} onChange={(event) => setForm({ ...form, contract_id: event.target.value })}>
                {contracts.map((contract) => (
                  <option key={contract.id} value={contract.id}>{contract.label}</option>
                ))}
              </select>
            ) : null}
            <textarea className="input" required minLength={3} maxLength={1000} rows={3} placeholder={t('dispute.summary')} aria-label={t('dispute.summary')} value={form.summary} onChange={(event) => setForm({ ...form, summary: event.target.value })} />
            <div>
              <button className="btn btn--primary" type="submit" disabled={!aboutCommission && contracts.length === 0}>
                {t('dispute.send')}
              </button>
            </div>
          </form>
        </Card>
      ) : null}
      {/* One card, one message: "not open yet" replaces "no disputes" when both are true. */}
      <Card title={t('dispute.title')} hint={t('dispute.subtitle')}>
        {list.loading ? <LoadingBlock rows={3} columns={2} /> : null}
        {list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : null}
        {list.data && list.data.items.length === 0 ? <EmptyState title={t(enabled === false ? 'dispute.off' : 'dispute.empty')} /> : null}
        {(list.data?.items ?? []).map((item) => (
          <div key={item.id} style={row}>
            <div style={line}>
              <strong>{t(`dispute.kind.${item.kind}`)}</strong>
              <Chip label={t(`dispute.state.${item.state}`)} tone={disputeOpen(item.state) ? 'warn' : 'neutral'} />
              {item.outcome ? <Chip label={t(`dispute.outcome.${item.outcome}`)} tone="good" /> : null}
              {item.adjustment_paisa ? <span className="card__hint">{t('dispute.adjustment', { amount: money(item.adjustment_paisa) })}</span> : null}
              <span className="card__hint">{date(item.created_at)}</span>
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => setSelected(selected === item.id ? null : item.id)}>
                {t('earn.why')}
              </button>
            </div>
            {selected === item.id ? <DisputeThread id={item.id} onChanged={list.reload} /> : null}
          </div>
        ))}
      </Card>
    </>
  );
}

function DisputeThread({ id, onChanged }: { id: string; onChanged: () => void }) {
  const { t, date } = useMoney();
  const detail = useApi<DisputeView>(`/market/disputes/${id}`);
  const [body, setBody] = useState('');
  const [error, setError] = useState<unknown>(null);
  const data = detail.data;

  async function act(action: 'RESPOND' | 'WITHDRAW' | 'ESCALATE') {
    setError(null);
    try {
      await api.post(`/market/disputes/${id}/events`, { action, body: body.trim() || null });
      setBody('');
      detail.reload();
      onChanged();
    } catch (caught) {
      setError(caught);
    }
  }

  async function addImage(file: File | undefined) {
    if (!file) return;
    setError(null);
    const form = new FormData();
    form.append('image', file);
    try {
      await upload(`/market/disputes/${id}/evidence`, form);
      detail.reload();
    } catch (caught) {
      setError(caught);
    }
  }

  if (detail.error) return <ErrorState error={detail.error} onRetry={detail.reload} />;
  if (!data) return null;
  const live = disputeOpen(data.state);
  return (
    <div style={{ display: 'grid', gap: 6, paddingTop: 6 }}>
      {error ? <ErrorState error={error} /> : null}
      <p className="card__hint">{data.summary}</p>
      {live ? <p className="card__hint">{t('dispute.frozen')} · {t('dispute.respondBy', { date: date(data.respond_by) })}</p> : null}
      <ul className="card__hint">
        {(data.events ?? []).map((event) => (
          <li key={event.id}>
            <strong>{event.mine ? t('dispute.you') : t(`dispute.side.${event.actor_side}` as StringKey)}</strong>
            {event.body ? `: ${event.body}` : ''}
            {event.images.map((url) => (
              <a key={url} href={url} target="_blank" rel="noreferrer noopener" style={{ marginLeft: 6 }}>
                🖼
              </a>
            ))}
          </li>
        ))}
      </ul>
      {data.resolution_note ? <p className="card__hint">{data.resolution_note}</p> : null}
      {live ? (
        <div style={{ display: 'grid', gap: 6, maxWidth: 480 }}>
          <textarea className="input" maxLength={2000} rows={2} placeholder={t('dispute.answer')} aria-label={t('dispute.answer')} value={body} onChange={(event) => setBody(event.target.value)} />
          <div style={line}>
            <button type="button" className="btn btn--primary btn--sm" disabled={body.trim().length < 3} onClick={() => void act('RESPOND')}>
              {t('dispute.answer')}
            </button>
            {data.state !== 'IN_MEDIATION' ? (
              <button type="button" className="btn btn--sm" onClick={() => void act('ESCALATE')}>
                {t('dispute.escalate')}
              </button>
            ) : null}
            {data.mine ? (
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => void act('WITHDRAW')}>
                {t('dispute.withdraw')}
              </button>
            ) : null}
            <label className="btn btn--ghost btn--sm">
              {t('dispute.evidence')}
              <input type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={(event) => void addImage(event.target.files?.[0])} />
            </label>
          </div>
        </div>
      ) : null}
    </div>
  );
}
