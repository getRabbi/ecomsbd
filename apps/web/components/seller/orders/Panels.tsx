'use client';

import dynamic from 'next/dynamic';
import Link from 'next/link';
import { useState, type FormEvent } from 'react';

import { OrderCreatorLine } from '@/components/market/OrderCreatorLine';
import type { OrderDetail } from '@/components/OrderPanel';
import { SidePanel } from '@/components/studio/SidePanel';
import { Holding, Pill, Thumb, useSums, useTitle } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import type { ListingView } from '@/lib/market';
import { errorMessage } from '@/lib/orders';
import { byHand, placeOf, type SellerOrder } from '@/lib/seller-orders';
import { phoneText } from '@/lib/seller-pay';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

import { STEP_TONE, useStepName } from './SellerOrders';

// The Workstation's own courier booking: one logic for both apps (D20), loaded when it opens.
const CourierBooking = dynamic(() => import('@/components/OrderPanel').then((m) => m.CourierBooking), {
  ssr: false,
  loading: () => <Holding height={180} />,
});

function useWork(onDone: () => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run(work: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await work();
      onDone();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }
  const alert = error ? (
    <p className="sf-bad" role="alert">
      {error}
    </p>
  ) : null;
  return { busy, run, alert, setError };
}

function What({ order }: { order: SellerOrder }) {
  const { t, money, num } = useSums();
  return (
    <div className="sl-orderhead">
      <Thumb url={order.image_url} name={order.product ?? ''} size={54} />
      <span>
        <b>{order.product}</b>
        <small>{[num(order.order_number), order.quantity > 1 ? t('s.ord.times', { n: order.quantity }) : null, order.more ? t('s.ord.andMore', { n: order.more }) : null].filter(Boolean).join(', ')}</small>
      </span>
      <b>{money(order.price_paisa)}</b>
    </div>
  );
}

/** Call first, then confirm or cancel. The full number is asked for once, and the API logs it. */
export function CallBuyer({ order, onClose, onDone }: { order: SellerOrder; onClose: () => void; onDone: () => void }) {
  const { t, num } = useSums();
  const { can } = useShop();
  const { busy, run, alert, setError } = useWork(onDone);
  const [phone, setPhone] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const [refusing, setRefusing] = useState(false);
  const mayCall = can('customer.export') && order.customer_id !== null;

  async function call() {
    setAsking(true);
    setError(null);
    try {
      const { phone: full } = await api.post<{ phone: string }>(`/customers/${order.customer_id}/reveal-phone`, { reason: `Call first, order ${order.order_number}` });
      setPhone(full);
      window.location.href = `tel:${full}`;
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setAsking(false);
    }
  }

  return (
    <SidePanel title={t('s.ord.call.title', { name: order.buyer ?? t('s.ord.call.buyer') })} back={t('s.ord.title')} onClose={onClose}>
      <div className="sl-paypanel" data-testid="call-buyer">
        <What order={order} />
        <p>{t('s.ord.call.why')}</p>
        <dl className="sf-sums">
          <div>
            <dt>{t('s.ord.call.number')}</dt>
            <dd>{num(phone ? phoneText(phone.replace(/^\+?88/, '')) : (order.phone_masked ?? ''))}</dd>
          </div>
          <div>
            <dt>{t('s.ord.col.place')}</dt>
            <dd>{placeOf(order)}</dd>
          </div>
        </dl>
        {mayCall ? (
          phone ? (
            <a className="sf-btn sf-btn--big" href={`tel:${phone}`}>
              {t('s.ord.call.go')}
            </a>
          ) : (
            <button type="button" className="sf-btn sf-btn--big" disabled={asking} onClick={() => void call()} data-testid="call-now">
              {t('s.ord.call.go')}
            </button>
          )
        ) : (
          <p className="sf-soft">{t('s.ord.call.locked')}</p>
        )}
        {alert}
        {refusing ? (
          <div className="sl-sure">
            <p>{t('s.ord.call.noSure')}</p>
            <button type="button" className="sf-btn sf-btn--big" onClick={() => setRefusing(false)}>
              {t('s.ord.call.keep')}
            </button>
            <button type="button" className="sf-btn sf-btn--main sf-btn--big" disabled={busy} onClick={() => void run(() => api.patch(`/orders/${order.id}`, { status: 'CANCELLED', cancellation_reason: t('s.ord.call.reason') }))}>
              {t('s.ord.call.noGo')}
            </button>
          </div>
        ) : (
          <>
            <button type="button" className="sf-btn sf-btn--main sf-btn--big" disabled={busy} onClick={() => void run(() => api.patch(`/orders/${order.id}`, { status: 'CONFIRMED' }))} data-testid="call-yes">
              {t('s.ord.call.yes')}
            </button>
            <button type="button" className="sf-btn sf-btn--big" onClick={() => setRefusing(true)}>
              {t('s.ord.call.no')}
            </button>
          </>
        )}
      </div>
    </SidePanel>
  );
}

/** Send: book a connected courier, or send it by hand and close it later. */
export function SendOrder({ order, onClose, onDone }: { order: SellerOrder; onClose: () => void; onDone: () => void }) {
  const { t, num } = useSums();
  const { busy, run, alert } = useWork(onDone);
  const [how, setHow] = useState<'courier' | 'hand'>('courier');
  const [tracking, setTracking] = useState('');
  const detail = useApi<OrderDetail>(how === 'courier' ? `/orders/${order.id}` : null);
  return (
    <SidePanel title={t('s.ord.send.title', { n: num(order.order_number) })} back={t('s.ord.title')} onClose={onClose}>
      <div className="sl-paypanel" data-testid="send-order">
        <What order={order} />
        <div className="sf-chips" role="group" aria-label={t('s.ord.do.send')}>
          {(['courier', 'hand'] as const).map((value) => (
            <button key={value} type="button" aria-pressed={how === value} onClick={() => setHow(value)} data-testid={`send-${value}`}>
              {t(value === 'courier' ? 'oc.byCourier' : 'oc.byHand')}
            </button>
          ))}
        </div>
        <p className="sf-soft">{t(how === 'courier' ? 'oc.byCourierHint' : 'oc.byHandHint')}</p>
        {alert}
        {how === 'courier' ? (
          detail.error ? (
            <ErrorState error={detail.error} onRetry={detail.reload} />
          ) : detail.data ? (
            <CourierBooking order={detail.data} onBooked={onDone} />
          ) : (
            <Holding height={180} />
          )
        ) : (
          <form
            className="sl-payform"
            onSubmit={(event) => {
              event.preventDefault();
              void run(() => api.post(`/consignments/orders/${order.id}/dispatch`, { provider: 'manual', tracking_code: tracking.trim() || undefined }));
            }}
          >
            <label className="sf-field">
              <span>{t('oc.tracking')}</span>
              <input className="sf-input" value={tracking} maxLength={120} onChange={(event) => setTracking(event.target.value)} />
            </label>
            <button type="submit" className="sf-btn sf-btn--main sf-btn--big sf-btn--wide" disabled={busy} data-testid="oc-ship-hand">
              {t('oc.recordShipped')}
            </button>
          </form>
        )}
      </div>
    </SidePanel>
  );
}

/** One order: who, where, the parcel, and what its creator earns and why. */
export function OrderPanel({ order, onClose, onAct, onFinish }: { order: SellerOrder; onClose: () => void; onAct: (what: 'call' | 'send') => void; onFinish: (status: 'DELIVERED' | 'RETURNED') => Promise<void> }) {
  const { t, money, num, when } = useSums();
  const { can } = useShop();
  const stepName = useStepName();
  const { busy, run, alert } = useWork(onClose);
  const lines: [string, string][] = [
    [t('s.ord.col.buyer'), [order.buyer, order.phone_masked ? num(order.phone_masked) : null].filter(Boolean).join(', ')],
    [t('s.ord.col.place'), placeOf(order)],
    [t('s.ord.col.date'), when(order.created_at)],
    [t('s.ord.cod'), money(order.cod_paisa)],
    [t('s.ord.parcel'), [order.courier && order.courier !== 'manual' ? order.courier : null, order.tracking_code ? num(order.tracking_code) : null].filter(Boolean).join(', ')],
  ];
  return (
    <SidePanel title={num(order.order_number)} back={t('s.ord.title')} onClose={onClose}>
      <div className="sl-paypanel" data-testid="order-panel">
        <What order={order} />
        <div>
          <Pill tone={STEP_TONE[order.step]}>{stepName(order.step)}</Pill>
        </div>
        <dl className="sf-sums">
          {lines.map(([key, value]) =>
            value ? (
              <div key={key}>
                <dt>{key}</dt>
                <dd>{value}</dd>
              </div>
            ) : null,
          )}
        </dl>
        <OrderCreatorLine orderId={order.id} />
        {alert}
        {order.step === 'confirm' && can('order.write') ? (
          <button type="button" className="sf-btn sf-btn--main sf-btn--big" onClick={() => onAct('call')}>
            {t('s.ord.do.call')}
          </button>
        ) : null}
        {order.step === 'ship' && can('order.book') ? (
          <button type="button" className="sf-btn sf-btn--main sf-btn--big" onClick={() => onAct('send')}>
            {t('s.ord.do.send')}
          </button>
        ) : null}
        {byHand(order) && can('order.book') ? (
          <div className="sl-payacts">
            <button type="button" className="sf-btn sf-btn--main sf-btn--big" disabled={busy} onClick={() => void run(() => onFinish('DELIVERED'))} data-testid="order-delivered">
              {t('s.ord.do.delivered')}
            </button>
            <button type="button" className="sf-btn sf-btn--big" disabled={busy} onClick={() => void run(() => onFinish('RETURNED'))}>
              {t('s.ord.do.returned')}
            </button>
          </div>
        ) : null}
        <Link className="sf-link" href={`/orders?order=${order.id}`}>
          {t('s.ord.inWork')}
        </Link>
      </div>
    </SidePanel>
  );
}

const EMPTY = { code: '', listing: '', qty: '1', name: '', phone: '', address: '', district: '' };

/** An order for a buyer who gave a creator's code: the slim form on the shop's own order create. */
export function AddOrder({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { t, money } = useSums();
  const titleOf = useTitle();
  const { busy, run, alert } = useWork(onDone);
  const listings = useApi<{ items: ListingView[] }>('/market/listings');
  const live = (listings.data?.items ?? []).filter((item) => item.status === 'ACTIVE' || item.status === 'PAUSED');
  const [form, setForm] = useState(EMPTY);
  const field = (key: keyof typeof EMPTY, label: string, more: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <label className="sf-field">
      <span>{label}</span>
      <input className="sf-input" required value={form[key]} onChange={(event) => setForm({ ...form, [key]: event.target.value })} {...more} />
    </label>
  );

  function submit(event: FormEvent) {
    event.preventDefault();
    const listing = live.find((item) => item.id === form.listing);
    if (!listing) return;
    void run(() =>
      api.post('/orders', {
        phone: form.phone.trim(),
        customer_name: form.name.trim(),
        address: form.address.trim(),
        district: form.district.trim() || undefined,
        items: [{ product_id: listing.product_id, quantity: Math.max(1, Number(form.qty) || 1), unit_price_paisa: listing.display_price_paisa }],
        creator_code: form.code.trim(),
      }),
    );
  }

  return (
    <SidePanel title={t('s.ord.addTitle')} back={t('s.ord.title')} onClose={onClose}>
      <form className="sl-payform" onSubmit={submit} data-testid="oc-add-form">
        <p className="sf-soft">{t('s.ord.addHint')}</p>
        {alert}
        {field('code', t('oc.code'), { autoCapitalize: 'characters', maxLength: 40 })}
        <label className="sf-field">
          <span>{t('s.ord.col.product')}</span>
          <select className="sf-input" required value={form.listing} onChange={(event) => setForm({ ...form, listing: event.target.value })}>
            <option value="" />
            {live.map((item) => (
              <option key={item.id} value={item.id}>
                {titleOf(item)}, {money(item.display_price_paisa)}
              </option>
            ))}
          </select>
        </label>
        {field('qty', t('oc.qty'), { type: 'number', inputMode: 'numeric', min: 1, max: 99 })}
        {field('name', t('oc.customerName'), { maxLength: 120, autoComplete: 'off' })}
        {field('phone', t('oc.customerPhone'), { inputMode: 'tel', maxLength: 20, autoComplete: 'off' })}
        {field('address', t('oc.address'), { maxLength: 300, autoComplete: 'off' })}
        {field('district', t('oc.district'), { maxLength: 80, required: false, autoComplete: 'off' })}
        <button type="submit" className="sf-btn sf-btn--main sf-btn--big sf-btn--wide" disabled={busy || !live.length}>
          {t('oc.addSubmit')}
        </button>
      </form>
    </SidePanel>
  );
}
