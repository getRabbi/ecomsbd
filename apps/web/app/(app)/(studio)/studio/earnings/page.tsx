'use client';

// Q-7: the money steps' names.
import '@/lib/network-screen-register';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense, useEffect, useRef, useState, type FormEvent } from 'react';

import { MonthlyBars } from '@/components/market/MonthlyBars';
import { BalanceCard, ReceiveMethodCard, StatementsCard } from '@/components/market/MoneyViews';
import { PageHeader } from '@/components/shell';
import { Card, Chip, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import type { StringKey } from '@/lib/i18n';
import {
  daysUntil,
  explainLine,
  type AttributedOrder,
  type ClaimView,
  type ContractView,
  type EarningsSummary,
} from '@/lib/market-deals';
import type { MoneySummary } from '@/lib/market-money';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';
import { stepOf, stepParam, type PipelineKey } from '@/lib/studio-home';
import { useApi } from '@/lib/useApi';

const BUCKETS = ['tracked', 'pending', 'on_hold', 'due', 'paid'] as const;
const STEPS = ['all', 'way', 'hold', 'due', 'paid'] as const;
const TONE: Record<string, 'good' | 'warn' | 'bad' | 'neutral'> = {
  EARNED: 'good',
  RELEASABLE: 'good',
  SETTLED: 'good',
  PAID_OUT: 'good',
  TRACKED: 'warn',
  PENDING: 'warn',
  VOID: 'neutral',
};

/**
 * Creator earnings (V5 §5.3.7, WP-M3.5): every amount says its state —
 * estimate, pending, on hold until a date, due from the seller (DIRECT), paid —
 * with a countdown to release and a "why?" for each figure. Orders show what
 * §3.13 allows: number, date, district, items, revenue, parcel status. Never the
 * customer. Claims ask the seller to count an order the creator brought.
 * WP-M4.5: where the creator receives money, the sellers' weekly statements
 * (Received / Not received), the ESCROW balance and withdrawal, and a dispute
 * on every commission.
 * Q-7: `?step=` (from Home's money steps) shows the orders at that step.
 */
export default function StudioEarningsPage() {
  return (
    <Suspense fallback={null}>
      <Earnings />
    </Suspense>
  );
}

function Earnings() {
  const { t, locale } = useSession();
  const summary = useApi<EarningsSummary>('/market/earnings/summary');
  const orders = useApi<{ items: AttributedOrder[] }>('/market/attributions');
  const moneySide = useApi<MoneySummary>('/market/money/summary');
  const [open, setOpen] = useState<string | null>(null);
  const asked = stepParam(useSearchParams().get('step'));
  const [step, setStep] = useState<PipelineKey | 'all'>(asked ?? 'all');
  const ordersCard = useRef<HTMLDivElement>(null);
  const settled = summary.data !== null && orders.data !== null && moneySide.data !== null;
  useEffect(() => {
    // Once the cards above have their height, or the page would move on from the orders.
    if (!asked || !settled) return;
    ordersCard.current?.querySelector('[aria-pressed="true"]')?.scrollIntoView({ block: 'nearest', inline: 'center' });
    ordersCard.current?.scrollIntoView({ block: 'start' });
  }, [asked, settled]);
  const shown = (orders.data?.items ?? []).filter(
    (order) => step === 'all' || order.commissions.some((row) => stepOf(row.state) === step),
  );
  const money = (paisa: number) => formatPaisa(paisa, { locale });

  return (
    <>
      <PageHeader title={t('nav.studioEarnings')} subtitle={t('earn.subtitle')} />
      <div className="content">
        {summary.error ? <ErrorState error={summary.error} onRetry={summary.reload} /> : null}
        {summary.data ? (
          <div className="grid2 earnbuckets">
            {BUCKETS.map((bucket) => {
              const entry = summary.data?.buckets[bucket];
              const hires = bucket === 'paid' ? summary.data?.hires_paid : undefined;
              return (
                <Card key={bucket} title={t(`earn.bucket.${bucket}`)} hint={t(`earn.bucketHint.${bucket}`)}>
                  <p style={{ fontSize: 22, margin: 0 }}>
                    {money((entry?.amount_paisa ?? 0) + (hires?.amount_paisa ?? 0))}
                    {bucket === 'tracked' || bucket === 'pending' ? (
                      <span className="card__hint"> · {t('earn.estimate')}</span>
                    ) : null}
                  </p>
                  <p className="card__hint">
                    {t('earn.count', { n: entry?.count ?? 0 })}
                    {hires?.count ? ` · ${t('earn.hires', { n: hires.count })}` : ''}
                  </p>
                </Card>
              );
            })}
          </div>
        ) : null}
        {summary.data && summary.data.open_clawbacks_paisa > 0 ? (
          <p className="card__hint">{t('earn.clawbacks', { amount: money(summary.data.open_clawbacks_paisa) })}</p>
        ) : null}
        {summary.data?.next_releases.length ? (
          <Card title={t('earn.nextReleases')}>
            <ul>
              {summary.data.next_releases.map((row) => (
                <li key={row.commission_id}>
                  {money(row.amount_paisa)} · {t('earn.releaseIn', { n: daysUntil(row.hold_until) })}
                </li>
              ))}
            </ul>
          </Card>
        ) : null}
        {moneySide.data?.balance && moneySide.data.settlement_mode === 'ESCROW' ? (
          <BalanceCard balance={moneySide.data.balance} onChanged={moneySide.reload} />
        ) : null}
        {moneySide.data ? (
          <ReceiveMethodCard current={moneySide.data.receive_method} onSaved={moneySide.reload} />
        ) : null}
        {moneySide.data ? (
          <StatementsCard side="creator" disputesEnabled={moneySide.data.disputes_enabled} />
        ) : null}
        <p>
          <Link className="btn btn--ghost btn--sm" href="/studio/disputes">
            {t('money.disputes')}
          </Link>
        </p>
        {summary.data ? (
          <Card title={t('earn.monthly')}>
            <MonthlyBars months={summary.data.months} locale={locale} caption={t('earn.monthly')} />
          </Card>
        ) : null}

        <div ref={ordersCard} className="earnorders">
        <Card title={t('earn.orders')}>
          {orders.error ? <ErrorState error={orders.error} onRetry={orders.reload} /> : null}
          {!orders.data && !orders.error ? <LoadingBlock rows={3} columns={3} /> : null}
          {orders.data?.items.length ? (
            <div className="tabbar" role="group" aria-label={t('earn.orders')} data-testid="earn-steps">
              {STEPS.map((key) => (
                <button key={key} type="button" className="tabbar__tab" aria-pressed={step === key} onClick={() => setStep(key)}>
                  {t(key === 'all' ? 'st.ordersAll' : `st.step.${key}`)}
                </button>
              ))}
            </div>
          ) : null}
          {orders.data && orders.data.items.length === 0 ? <EmptyState title={t('earn.ordersEmpty')} /> : null}
          {orders.data?.items.length && !shown.length ? <EmptyState title={t('st.ordersNone')} /> : null}
          {shown.map((order) => (
            <div key={order.id} style={{ borderTop: '1px solid var(--stroke)', padding: '8px 0' }}>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                <strong>{order.order_number}</strong>
                <span className="card__hint">
                  {new Date(order.order_created_at).toLocaleDateString(locale === 'bn' ? 'bn-BD' : 'en-GB')}
                  {order.district ? ` · ${order.district}` : ''}
                  {` · ${order.items.map((item) => `${item.name} × ${item.qty}`).join(', ')}`}
                </span>
                {order.commissions.map((row) => (
                  <Chip key={row.id} label={`${t(`earn.state.${row.state}` as StringKey)} · ${money(row.net_to_creator_paisa)}`} tone={TONE[row.state] ?? 'neutral'} />
                ))}
                <button type="button" className="btn btn--ghost btn--sm" onClick={() => setOpen(open === order.id ? null : order.id)}>
                  {t('earn.why')}
                </button>
                {moneySide.data?.disputes_enabled && order.commissions[0] ? (
                  <Link className="btn btn--ghost btn--sm" href={`/studio/disputes?commission=${order.commissions[0].id}`}>
                    {t('dispute.openShort')}
                  </Link>
                ) : null}
              </div>
              {open === order.id ? (
                <ul className="card__hint">
                  {order.commissions.flatMap((row) => [
                    ...(row.estimate ? [t('earn.estimateWhy')] : []),
                    ...(row.hold_until && row.state === 'EARNED'
                      ? [t('earn.releaseIn', { n: daysUntil(row.hold_until) })]
                      : []),
                    ...(row.void_reason ? [t('earn.voidWhy', { reason: row.void_reason })] : []),
                    ...row.explain.map((step) => explainLine(step, (key, vars) => t(key as StringKey, vars), money)),
                  ]).map((text, index) => (
                    <li key={index}>{text}</li>
                  ))}
                </ul>
              ) : null}
            </div>
          ))}
        </Card>
        </div>
        <ClaimCard />
      </div>
    </>
  );
}

function ClaimCard() {
  const { t } = useSession();
  const contracts = useApi<{ items: ContractView[] }>('/market/contracts');
  const claims = useApi<{ items: ClaimView[] }>('/market/attribution-claims');
  const [form, setForm] = useState({ contract_id: '', order_number: '', note: '' });
  const [error, setError] = useState<unknown>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const contractId = form.contract_id || contracts.data?.items[0]?.id;
    if (!contractId || !form.order_number.trim()) return;
    setError(null);
    try {
      await api.post('/market/attribution-claims', {
        contract_id: contractId,
        order_number: form.order_number.trim(),
        note: form.note.trim() || null,
      });
      setForm({ ...form, order_number: '', note: '' });
      claims.reload();
    } catch (caught) {
      setError(caught);
    }
  }

  return (
    <Card title={t('earn.claim.title')} hint={t('earn.claim.hint')}>
      {error ? <ErrorState error={error} /> : null}
      <form onSubmit={(event) => void submit(event)} style={{ display: 'grid', gap: 8, maxWidth: 480 }}>
        <select className="select" aria-label={t('deal.seller.inviteDeal')} value={form.contract_id} onChange={(event) => setForm({ ...form, contract_id: event.target.value })}>
          {(contracts.data?.items ?? []).map((contract) => (
            <option key={contract.id} value={contract.id}>
              {contract.listing.title_en ?? contract.id} · {contract.counterpart.name ?? ''}
            </option>
          ))}
        </select>
        <input className="input" required maxLength={40} placeholder={t('earn.claim.number')} aria-label={t('earn.claim.number')} value={form.order_number} onChange={(event) => setForm({ ...form, order_number: event.target.value })} />
        <input className="input" maxLength={500} placeholder={t('earn.claim.note')} aria-label={t('earn.claim.note')} value={form.note} onChange={(event) => setForm({ ...form, note: event.target.value })} />
        <div>
          <button className="btn btn--primary" type="submit" disabled={!contracts.data?.items.length}>
            {t('earn.claim.send')}
          </button>
        </div>
      </form>
      <ul>
        {(claims.data?.items ?? []).map((claim) => (
          <li key={claim.id}>
            {claim.order_number} · {t(`deal.state.${claim.state === 'PENDING' ? 'PENDING' : claim.state === 'APPROVED' ? 'APPROVED' : 'DECLINED'}`)}
            {claim.decline_reason ? ` · ${claim.decline_reason}` : ''}
          </li>
        ))}
      </ul>
    </Card>
  );
}
