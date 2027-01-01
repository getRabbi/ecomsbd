'use client';

import Link from 'next/link';
import { useState, type FormEvent } from 'react';

import { OfferBanner } from '@/components/fees/OfferBanner';
import { OnlineCheckout } from '@/components/fees/OnlineCheckout';
import { OnlineHistory } from '@/components/fees/OnlineHistory';
import { SidePanel } from '@/components/studio/SidePanel';
import { Holding, Nothing, Panel, Pill, Thumb, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { pct } from '@/lib/fees';
import type { FeeInvoice, FeeInvoices } from '@/lib/market-money';
import { errorMessage } from '@/lib/orders';
import { onlineCopy } from '@/lib/online-pay';
import { PLAN_PAGE } from '@/lib/plans';
import type { RunningBill, SellerPayments, UnpaidBill } from '@/lib/seller-pay';
import { useApi } from '@/lib/useApi';

type BillList = FeeInvoices & { running?: RunningBill };

/** Growth is sold under the code `starter` (`docs/PRICING_BOOK.md`). */
const PLAN_NAMES: Record<string, [string, string]> = { free: ['Free', 'ফ্রি'], starter: ['Growth', 'গ্রোথ'], pro: ['Pro', 'প্রো'] };

function useBill() {
  const sums = useSums();
  return {
    ...sums,
    /** "2026-12" in words. */
    monthOf: (month: string) => sums.monthYear(`${month.slice(0, 7)}-15`),
    planOf: (code: string) => (PLAN_NAMES[code] ?? [code, code])[sums.locale === 'bn' ? 1 : 0],
  };
}

/** The bill on the first tab: the unpaid one, or what this month comes to so far. */
export function BillCard({ bill, running, fee }: { bill: UnpaidBill | null; running: RunningBill; fee: SellerPayments['fee'] }) {
  const { t, money, dayMonth, monthOf } = useBill();
  const [how, setHow] = useState(false);
  const late = bill !== null && bill.state === 'OPEN' && bill.days_late > 0;
  const line = !bill
    ? running.amount_paisa > 0
      ? t('s.bill.soFar', { day: dayMonth(running.comes_at), n: running.due_days })
      : t('s.bill.none')
    : bill.state === 'SUBMITTED'
      ? t('s.bill.checking')
      : late
        ? t('s.bill.late', { n: bill.days_late })
        : t('s.bill.due', { day: dayMonth(bill.due_at) });
  return (
    <section className="sf-card sl-bill" data-testid="bill-card">
      <div className="sl-bill__row">
        <Thumb url="/brand/logo-mark.png" name="ecomsbd" size={46} />
        <span className="sl-bill__words">
          <b>{t('s.bill.of', { month: monthOf(bill?.month ?? running.month) })}</b>
          <span data-late={late || undefined}>{line}</span>
        </span>
        <b className="sl-bill__sum">{money(bill?.amount_paisa ?? running.amount_paisa)}</b>
        {bill?.state === 'OPEN' ? (
          <Link className={`sf-btn ${late ? 'sf-btn--main' : ''}`} href="/creators/money?tab=bills">
            {t('s.bill.pay')}
          </Link>
        ) : running.amount_paisa > 0 && !bill ? (
          <button type="button" className="sf-btn" onClick={() => setHow(true)}>
            {t('s.bill.how')}
          </button>
        ) : null}
      </div>
      <FeeLine fee={fee} />
      {how ? <HowItAdds onClose={() => setHow(false)} /> : null}
    </section>
  );
}

function FeeLine({ fee }: { fee: SellerPayments['fee'] }) {
  const { t, locale, planOf } = useBill();
  return (
    <p className="sl-bill__fee">
      {t('s.bill.rate', { rate: pct(fee.bps, locale), plan: planOf(fee.plan) })}{' '}
      <Link className="sf-link" href={PLAN_PAGE}>
        {t('s.bill.cheaper')}
      </Link>
    </p>
  );
}

function HowItAdds({ onClose }: { onClose: () => void }) {
  const { t, monthOf } = useBill();
  const list = useApi<BillList>('/market/fee-invoices');
  const running = list.data?.running;
  return (
    <SidePanel title={running ? t('s.bill.of', { month: monthOf(running.month) }) : t('s.bill.title')} back={t('s.pay.back')} onClose={onClose}>
      {list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : running ? <Sums running={running} /> : <Holding height={200} />}
    </SidePanel>
  );
}

function Sums({ running }: { running: RunningBill }) {
  const { t, money, dayMonth } = useBill();
  const lines: ['fees' | 'offers' | 'credits' | 'before', number][] = [
    ['fees', (running.fees_paisa ?? running.amount_paisa) + (running.discount_paisa ?? 0)],
    ['offers', -(running.discount_paisa ?? 0)],
    ['credits', -(running.credits_paisa ?? 0)],
    ['before', running.before_paisa ?? 0],
  ];
  return (
    <>
      <dl className="sf-sums" data-testid="bill-sums">
        {lines.map(([key, paisa]) =>
          paisa || key === 'fees' ? (
            <div key={key}>
              <dt>{t(`s.bill.${key}`)}</dt>
              <dd>{paisa < 0 ? `−${money(-paisa)}` : money(paisa)}</dd>
            </div>
          ) : null,
        )}
        <div data-total>
          <dt>{t('s.bill.total')}</dt>
          <dd>{money(running.amount_paisa)}</dd>
        </div>
      </dl>
      <p className="sf-soft">{t('s.bill.soFar', { day: dayMonth(running.comes_at), n: running.due_days })}</p>
    </>
  );
}

/** The bills tab: this month so far, then every bill with its state and how to pay it. */
export function Bills({ fee }: { fee: SellerPayments['fee'] | null }) {
  const { t, money, dayMonth, monthOf } = useBill();
  const list = useApi<BillList>('/market/fee-invoices');
  const [paying, setPaying] = useState<FeeInvoice | null>(null);
  const data = list.data;
  if (list.error && !data) return <ErrorState error={list.error} onRetry={list.reload} />;
  if (!data) return <Holding height={320} />;
  const online = data.online?.available === true;
  // An older API does not say: then the form is there, as it always was.
  const byTrx = data.manual?.available !== false;
  return (
    <>
      <OfferBanner />
      {data.running ? (
        <Panel title={t('s.bill.of', { month: monthOf(data.running.month) })}>
          <Sums running={data.running} />
          {fee ? <FeeLine fee={fee} /> : null}
        </Panel>
      ) : null}
      {data.items.length ? (
        <Panel title={t('s.bill.list')} testId="bills">
          <ul className="sl-pays">
            {data.items.map((bill) => (
              <li key={bill.id} className="sl-pay" data-testid="bill-row">
                <span className="sl-pay__who">
                  <b>{monthOf(bill.month)}</b>
                  <span className="sf-soft">
                    {bill.state === 'OPEN' ? t('s.bill.due', { day: dayMonth(bill.due_at) }) : bill.state === 'SUBMITTED' ? t('s.bill.checking') : bill.paid_at ? t('s.bill.paidOn', { day: dayMonth(bill.paid_at) }) : ''}
                    {bill.credits_paisa ? ` ${t('s.bill.credits')}: ${money(bill.credits_paisa)}` : ''}
                  </span>
                </span>
                <span className="sl-pay__state">
                  <Pill tone={bill.state === 'PAID' ? 'good' : bill.state === 'OPEN' ? 'bad' : 'wait'}>{t(`s.bill.is.${bill.state}`)}</Pill>
                </span>
                <b className="sl-pay__sum">{money(bill.amount_paisa)}</b>
                {bill.state === 'OPEN' && (online || byTrx) ? (
                  <button type="button" className="sf-btn sf-btn--main" onClick={() => setPaying(bill)} data-testid="bill-pay">
                    {t('s.bill.pay')}
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        </Panel>
      ) : (
        <Nothing title={t('s.bill.empty')} hint={t('s.bill.emptyHint')} />
      )}
      <OnlineHistory purpose="MARKET_FEE" />
      {paying ? (
        <PayBill
          bill={paying}
          list={data}
          byTrx={byTrx}
          onClose={() => setPaying(null)}
          onPaid={() => {
            setPaying(null);
            list.reload();
          }}
        />
      ) : null}
    </>
  );
}

function PayBill({ bill, list, byTrx, onClose, onPaid }: { bill: FeeInvoice; list: BillList; byTrx: boolean; onClose: () => void; onPaid: () => void }) {
  const { t, locale, money, monthOf } = useBill();
  const online = list.online?.available ? list.online : null;
  const title = t('s.bill.of', { month: monthOf(bill.month) });
  const form = byTrx ? <TrxBill id={bill.id} onPaid={onPaid} /> : null;
  return (
    <SidePanel title={title} back={t('s.pay.back')} onClose={onClose}>
      <p className="sl-paysum">
        <b>{money(bill.amount_paisa)}</b>
      </p>
      {online ? <OnlineCheckout purchase={{ invoice_id: bill.id }} item={title} totalPaisa={bill.amount_paisa} offer={online} /> : null}
      {online && form ? (
        <details className="onlinepay__other">
          <summary>{onlineCopy[locale].orManual}</summary>
          {form}
        </details>
      ) : (
        form
      )}
    </SidePanel>
  );
}

/** By sending the money and typing its TrxID; a person at ecomsbd checks it. */
function TrxBill({ id, onPaid }: { id: string; onPaid: () => void }) {
  const { t } = useSums();
  const [form, setForm] = useState({ method: 'BKASH', payer_number: '', trx_id: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function send(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post(`/market/fee-invoices/${id}/pay`, form);
      onPaid();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="sl-payform" onSubmit={(event) => void send(event)} data-testid="bill-trx">
      <h3>{t('s.bill.trx')}</h3>
      <label className="sf-field">
        <span>{t('money.fee.method')}</span>
        <select className="sf-input" value={form.method} onChange={(event) => setForm({ ...form, method: event.target.value })}>
          <option value="BKASH">{t('s.pay.method.BKASH')}</option>
          <option value="NAGAD">{t('s.pay.method.NAGAD')}</option>
        </select>
      </label>
      <label className="sf-field">
        <span>{t('money.fee.payer')}</span>
        <input className="sf-input" required inputMode="tel" autoComplete="tel" maxLength={20} value={form.payer_number} onChange={(event) => setForm({ ...form, payer_number: event.target.value })} />
      </label>
      <label className="sf-field">
        <span>{t('money.fee.trx')}</span>
        <input className="sf-input sl-trx" required autoCapitalize="characters" spellCheck={false} maxLength={40} value={form.trx_id} onChange={(event) => setForm({ ...form, trx_id: event.target.value })} />
      </label>
      {error ? (
        <p className="sf-bad" role="alert">
          {error}
        </p>
      ) : null}
      <button type="submit" className="sf-btn sf-btn--main sf-btn--big sf-btn--wide" disabled={busy}>
        {t('money.fee.send')}
      </button>
    </form>
  );
}
