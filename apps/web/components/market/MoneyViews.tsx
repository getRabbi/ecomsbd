'use client';

import { useEffect, useRef, useState, type FormEvent } from 'react';

import { OnlineCheckout } from '@/components/fees/OnlineCheckout';
import { OnlineHistory } from '@/components/fees/OnlineHistory';
import { Card, Chip, EmptyState, ErrorState, LoadingBlock, Row } from '@/components/ui';
import { api, upload } from '@/lib/api';
import type { StringKey } from '@/lib/i18n';
import {
  canConfirm,
  disputeOpen,
  feeChanged,
  needsAnswer,
  paidLine,
  requestKey,
  statementTone,
  takaToPaisa,
  withdrawalBody,
  withdrawalOf,
  type CreatorBalance,
  type DisputeKind,
  type DisputeView,
  type RailOperation,
  type ReceiveMethod,
  type SellerWallet,
  type StatementDetail,
  type StatementView,
  type WalletOffer,
  type Withdrawal,
} from '@/lib/market-money';
import { feesCopy, pct } from '@/lib/fees';
import { formatPaisa } from '@/lib/money';
import { onlineCopy } from '@/lib/online-pay';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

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
 * A creator's weekly statements (DIRECT, §3.9): "Received" or "Not received" (which opens a
 * NON_PAYMENT dispute). A shop pays them in `seller/money`.
 */
export function StatementsCard({ disputesEnabled }: { disputesEnabled: boolean }) {
  const { t, money, date } = useMoney();
  const list = useApi<{ items: StatementView[] }>('/market/statements');
  const [open, setOpen] = useState<string | null>(null);
  const items = list.data?.items ?? [];
  return (
    <Card title={t('money.creator.statements')}>
      {list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : null}
      {!list.data && !list.error ? <LoadingBlock rows={2} columns={3} /> : null}
      {list.data && items.length === 0 ? <EmptyState icon="money" title={t('money.creator.statementsEmpty')} /> : null}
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
            {needsAnswer(item.state) ? null : (
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => setOpen(open === item.id ? null : item.id)}>
                {t('earn.why')}
              </button>
            )}
          </div>
          {open === item.id || needsAnswer(item.state) ? <StatementDetailView id={item.id} disputesEnabled={disputesEnabled} onChanged={list.reload} /> : null}
        </div>
      ))}
    </Card>
  );
}

function StatementDetailView({ id, disputesEnabled, onChanged }: { id: string; disputesEnabled: boolean; onChanged: () => void }) {
  const { t, money, date } = useMoney();
  const detail = useApi<StatementDetail>(`/market/statements/${id}`);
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
      </span>
      {data.payout_note ? (
        <span data-testid="statement-shop-note" style={{ whiteSpace: 'pre-line' }}>
          {t('money.shopNote')}: {data.payout_note}
        </span>
      ) : null}
      <span>
        {t('money.orders')}: {data.commissions.map((c) => `${c.order_number ?? '—'} (${money(c.net_to_creator_paisa)})`).join(', ')}
      </span>
      {data.trx_ref ? <span>{paidLine(data.trx_ref)}</span> : null}
      {data.proof_url ? (
        <a href={data.proof_url} target="_blank" rel="noreferrer noopener" data-testid="statement-proof">
          {t('money.seeProof')}
        </a>
      ) : null}
      {data.check_until ? <strong data-testid="statement-answer-by">{t('money.answerBy', { date: date(data.check_until) })}</strong> : null}
      {canConfirm(data.state) ? (
        <div style={{ display: 'grid', gap: 6, maxWidth: 480 }}>
          <div style={line}>
            <button type="button" className="btn btn--primary btn--sm" disabled={busy} onClick={() => void act(`/market/statements/${id}/received`)}>
              {t('money.markReceived')}
            </button>
            {/* "Not received" answers a payment the shop marked as sent, with disputes off too. */}
            {disputesEnabled || data.state === 'PAID_MARKED' ? (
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
    </div>
  );
}

/**
 * The wallet a shop pays its creators from. Money comes in on EPS's page, like every other online
 * payment; what is free goes back through support, who refund the payment it came with.
 */
export function WalletCard({ wallet }: { wallet: SellerWallet }) {
  const { t, locale, money } = useMoney();
  const offer = useApi<WalletOffer>('/market/wallet');
  const history = useApi<{ items: RailOperation[] }>('/market/rail-operations');
  const [amount, setAmount] = useState('');
  const [asked, setAsked] = useState<number | null>(null);
  const paisa = takaToPaisa(amount);
  const { min_top_up_paisa: min, max_top_up_paisa: max, online } = offer.data ?? {};
  const fits = paisa !== null && min !== undefined && max !== undefined && paisa >= min && paisa <= max && paisa % 100 === 0;
  const range = min !== undefined && max !== undefined ? t('money.wallet.range', { min: money(min), max: money(max) }) : '';
  const words = onlineCopy[locale];

  return (
    <Card title={t('money.wallet')}>
      <p style={{ fontSize: 22, margin: 0 }} data-testid="wallet-free">
        {t('money.wallet.balance', { amount: money(wallet.wallet_paisa) })}
      </p>
      <p className="card__hint">{t('money.wallet.reserved', { amount: money(wallet.reserved_paisa) })}</p>
      {wallet.funding_needed_paisa > 0 ? <p className="field__error">{t('money.wallet.needed', { amount: money(wallet.funding_needed_paisa) })}</p> : null}
      <p className="card__hint">{t('money.wallet.about')}</p>
      {offer.error && !offer.data ? <ErrorState error={offer.error} onRetry={offer.reload} /> : null}
      {online?.available ? (
        <form
          style={line}
          onSubmit={(event) => {
            event.preventDefault();
            if (fits) setAsked(paisa);
          }}
        >
          <input
            className="input"
            inputMode="numeric"
            placeholder={t('money.wallet.amount')}
            aria-label={t('money.wallet.amount')}
            aria-describedby="wallet-range"
            aria-invalid={(amount !== '' && !fits) || undefined}
            value={amount}
            onChange={(event) => {
              setAmount(event.target.value);
              setAsked(null);
            }}
            data-testid="wallet-amount"
          />
          <button type="submit" className="btn btn--primary btn--sm" disabled={!fits} data-testid="wallet-add">
            {t('money.wallet.deposit')}
          </button>
          <span id="wallet-range" className={amount !== '' && !fits ? 'field__error' : 'card__hint'}>
            {range}
          </span>
        </form>
      ) : null}
      {online && !online.available ? <p className="card__hint">{t('money.wallet.off')}</p> : null}
      {asked !== null && online?.available ? (
        <OnlineCheckout key={asked} purchase={{ wallet_paisa: asked }} item={t('money.wallet')} totalPaisa={asked} offer={online} once={words.walletOnce} agree={words.walletAgree} />
      ) : null}
      <Operations items={history.data?.items} />
      <OnlineHistory purpose="MARKET_WALLET" />
      <p className="card__hint">{t('money.wallet.back')}</p>
    </Card>
  );
}

/** The seller's deposits and refunds. */
function Operations({ items }: { items: RailOperation[] | undefined }) {
  const { t, money, date } = useMoney();
  if (!items?.length) return null;
  return (
    <ul className="card__hint">
      {items.map((op) => (
        <li key={op.id}>
          {t(`money.op.${op.kind}` as StringKey)} · {money(op.amount_paisa)} · {t(`money.op.${op.status}` as StringKey)} · {date(op.created_at)}
        </li>
      ))}
    </ul>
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
            <textarea className="input textarea" required minLength={3} maxLength={1000} rows={3} placeholder={t('dispute.summary')} aria-label={t('dispute.summary')} value={form.summary} onChange={(event) => setForm({ ...form, summary: event.target.value })} />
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
                {t(item.state === 'OPEN' && !item.mine ? 'dispute.answer' : 'earn.why')}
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
          <textarea className="input textarea" maxLength={2000} rows={2} placeholder={t('dispute.answer')} aria-label={t('dispute.answer')} value={body} onChange={(event) => setBody(event.target.value)} />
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
