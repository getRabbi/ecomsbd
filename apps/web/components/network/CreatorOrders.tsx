'use client';

import '@/lib/network-screen-register';

import dynamic from 'next/dynamic';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { useState, type FormEvent } from 'react';

import { Tabs } from '@/components/glass/Tabs';
import { OrderCreatorLine } from '@/components/market/OrderCreatorLine';
import type { OrderDetail as PanelOrder } from '@/components/OrderPanel';
import { Card, Chip, Drawer, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api, type Page } from '@/lib/api';
import { closesByHand, ORDER_STEPS, orderStep, stepCounts, type OrderStep } from '@/lib/creator-orders';
import type { StringKey } from '@/lib/i18n';
import { withLoader } from '@/lib/logo-loader';
import type { ListingView } from '@/lib/market';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import type { OrderSummary } from '@/lib/types';
import { useApi } from '@/lib/useApi';

// Q-1 item 4: the Workstation's courier booking (OrderPanel) loads when a booking opens.
const CourierBooking = dynamic(() => import('@/components/OrderPanel').then((m) => m.CourierBooking), {
  ssr: false,
  loading: () => <LoadingBlock rows={2} columns={1} />,
});

const STEP_LABEL: Record<OrderStep, StringKey> = {
  confirm: 'oc.step.confirm',
  ship: 'oc.step.ship',
  way: 'oc.step.way',
  delivered: 'oc.step.delivered',
  returned: 'oc.step.returned',
  cancelled: 'oc.step.cancelled',
};
const STEP_TONE = { confirm: 'warn', ship: 'warn', way: 'neutral', delivered: 'good', returned: 'bad', cancelled: 'neutral' } as const;

/**
 * D6: Deals › "Orders from creators" (SellerDeals.dc.html): every order that came
 * with a creator's link or code, and the one action that moves it on. Ship by a
 * connected courier (tracked, counts by itself) or by hand (then "Delivered" or
 * "Returned" by hand). The commission counts on delivery; "Why?" explains a void.
 */
export function CreatorOrders() {
  const { t, locale } = useSession();
  const { can } = useShop();
  const orders = useApi<Page<OrderSummary>>('/orders', { via_creator: true, limit: 100 });
  // Orders from the deal's order page wait in the Inbox until the shop confirms them.
  const drafts = useApi<{ ready: number; needs_info: number }>(can('order.write') ? '/chat-orders/summary' : null);
  const toCheck = (drafts.data?.ready ?? 0) + (drafts.data?.needs_info ?? 0);
  const [filter, setFilter] = useState<OrderStep | ''>('');
  const [shipping, setShipping] = useState<OrderSummary | null>(null);
  const [why, setWhy] = useState<OrderSummary | null>(null);
  // R2 F3: the palette's "Add an order with a creator code" opens the form (`&add=1`).
  // R2 F4: "Add an order with a creator code" (Deals header, palette) arrives as `&add=1`.
  const router = useRouter();
  const asked = useSearchParams()?.get('add') === '1';
  const [adding, setAdding] = useState(asked);
  const [seenAsk, setSeenAsk] = useState(asked);
  if (asked !== seenAsk) {
    setSeenAsk(asked);
    if (asked) setAdding(true);
  }
  const closeAdd = () => {
    setAdding(false);
    if (asked) router.replace('/creators/deals?tab=orders', { scroll: false });
  };
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const all = orders.data?.items ?? [];
  const counts = stepCounts(all);
  const shown = filter ? all.filter((order) => orderStep(order) === filter) : all;

  async function run(id: string, work: () => Promise<unknown>) {
    setBusy(id);
    setError(null);
    try {
      await work();
      orders.reload();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(null);
    }
  }

  async function close(order: OrderSummary, status: 'DELIVERED' | 'RETURNED') {
    await run(order.id, async () => {
      const detail = await withLoader(api.get<PanelOrder>(`/orders/${order.id}`));
      if (!detail.consignment_id) throw new Error(t('oc.noParcel'));
      await api.post(`/consignments/${detail.consignment_id}/outcome`, { status });
    });
  }

  return (
    <div className="stack" data-testid="creator-orders">
      <Card>
        <div className="card__body">
          <ol className="howcount" aria-label={t('oc.howTitle')}>
            <li>{t('oc.how1')}</li>
            <li>{t('oc.how2')}</li>
            <li>{t('oc.how3')}</li>
          </ol>
        </div>
      </Card>
      {toCheck > 0 ? (
        <div className="notice" role="status" data-testid="orders-to-check">
          {t('sh.need.check', { n: new Intl.NumberFormat(locale === 'bn' ? 'bn-BD' : 'en-BD').format(toCheck) })}{' '}
          <Link href="/inbox" className="btn btn--sm btn--primary">
            {t('sh.need.checkCta')}
          </Link>
        </div>
      ) : null}
      <div className="toolbar toolbar--flat">
        <div className="chiprow" role="group" aria-label={t('oc.filter')}>
          {ORDER_STEPS.map((step) => (
            <button
              key={step}
              type="button"
              className={`filterchip${filter === step ? ' filterchip--on' : ''}`}
              aria-pressed={filter === step}
              onClick={() => setFilter(filter === step ? '' : step)}
            >
              {t(STEP_LABEL[step])} · {counts[step]}
            </button>
          ))}
        </div>
        {can('order.write') ? (
          <button type="button" className="btn btn--sm" onClick={() => setAdding(true)} data-testid="oc-add">
            {t('oc.add')}
          </button>
        ) : null}
      </div>
      {error ? <ErrorState error={error} /> : null}
      {orders.error ? <ErrorState error={orders.error} onRetry={orders.reload} /> : null}
      <Card>
        {!orders.data && !orders.error ? <LoadingBlock rows={4} columns={5} /> : null}
        {orders.data && shown.length === 0 ? (
          <EmptyState title={t(filter ? 'oc.emptyFilter' : 'oc.empty')} hint={filter ? undefined : t('oc.emptyHint')} />
        ) : null}
        {shown.length ? (
          <div className="tablewrap" tabIndex={0}>
            <table className="table">
              <thead>
                <tr>
                  <th>{t('oc.col.order')}</th>
                  <th>{t('oc.col.customer')}</th>
                  <th>{t('oc.col.creator')}</th>
                  <th>{t('oc.col.amount')}</th>
                  <th>{t('oc.col.status')}</th>
                  <th aria-label={t('oc.col.action')} />
                </tr>
              </thead>
              <tbody>
                {shown.map((order) => {
                  const step = orderStep(order);
                  return (
                    <tr key={order.id} data-step={step}>
                      <td>
                        <strong>#{order.order_number}</strong>
                        <div className="table__sub">{new Date(order.created_at).toLocaleString(locale === 'bn' ? 'bn-BD' : 'en-GB', { dateStyle: 'medium', timeStyle: 'short' })}</div>
                      </td>
                      <td>
                        {order.customer_name ?? '—'}
                        <span className="table__sub">{order.delivery_area ?? order.delivery_district ?? ''}</span>
                      </td>
                      <td>{order.creator_handle ? `@${order.creator_handle}` : '—'}</td>
                      <td>{formatPaisa(order.cod_amount_paisa, { locale })}</td>
                      <td>
                        <Chip label={t(STEP_LABEL[step])} tone={STEP_TONE[step]} />
                      </td>
                      <td className="table__actions">
                        {step === 'confirm' && can('order.write') ? (
                          <button type="button" className="btn btn--sm btn--primary" disabled={busy === order.id} onClick={() => void run(order.id, () => api.patch(`/orders/${order.id}`, { status: 'CONFIRMED' }))}>
                            {t('oc.confirm')}
                          </button>
                        ) : null}
                        {step === 'ship' && can('order.book') ? (
                          <button type="button" className="btn btn--sm btn--primary" onClick={() => setShipping(order)} data-testid="oc-ship">
                            {t('oc.ship')}
                          </button>
                        ) : null}
                        {closesByHand(order) && can('order.book') ? (
                          <>
                            <button type="button" className="btn btn--sm btn--primary" disabled={busy === order.id} onClick={() => void close(order, 'DELIVERED')} data-testid="oc-delivered">
                              {t('oc.markDelivered')}
                            </button>
                            <button type="button" className="btn btn--sm btn--ghost" disabled={busy === order.id} onClick={() => void close(order, 'RETURNED')}>
                              {t('oc.markReturned')}
                            </button>
                          </>
                        ) : null}
                        {step === 'delivered' || step === 'returned' ? (
                          <button type="button" className="btn btn--sm btn--ghost" onClick={() => setWhy(order)}>
                            {t(step === 'delivered' ? 'oc.counted' : 'oc.why')}
                          </button>
                        ) : null}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : null}
      </Card>
      {shipping ? <ShipDrawer order={shipping} onClose={() => setShipping(null)} onDone={() => { setShipping(null); orders.reload(); }} /> : null}
      {why ? (
        <Drawer title={`#${why.order_number}`} onClose={() => setWhy(null)}>
          <OrderCreatorLine orderId={why.id} />
        </Drawer>
      ) : null}
      {adding ? <AddCreatorOrder onClose={closeAdd} onDone={() => { closeAdd(); orders.reload(); }} /> : null}
    </div>
  );
}

/** Ship: book a connected courier, or ship it by hand and close it later. */
function ShipDrawer({ order, onClose, onDone }: { order: OrderSummary; onClose: () => void; onDone: () => void }) {
  const { t } = useSession();
  const [how, setHow] = useState<'courier' | 'hand'>('courier');
  const detail = useApi<PanelOrder>(how === 'courier' ? `/orders/${order.id}` : null);
  const [tracking, setTracking] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function byHand(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post(`/consignments/orders/${order.id}/dispatch`, { provider: 'manual', tracking_code: tracking.trim() || undefined });
      onDone();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Drawer title={t('oc.shipTitle', { n: order.order_number })} onClose={onClose} wide={how === 'courier'}>
      <div className="stack">
        <Tabs
          label={t('oc.shipTitle', { n: order.order_number })}
          value={how}
          onChange={setHow}
          options={[
            { value: 'courier', label: t('oc.byCourier') },
            { value: 'hand', label: t('oc.byHand') },
          ]}
        />
        <p className="card__hint">{t(how === 'courier' ? 'oc.byCourierHint' : 'oc.byHandHint')}</p>
        {error ? <ErrorState error={error} /> : null}
        {how === 'courier' ? (
          detail.error ? (
            <ErrorState error={detail.error} onRetry={detail.reload} />
          ) : detail.data ? (
            <CourierBooking order={detail.data} onBooked={onDone} />
          ) : (
            <LoadingBlock rows={2} columns={2} />
          )
        ) : (
          <form className="form" onSubmit={(event) => void byHand(event)}>
            <label className="field">
              <span className="field__label">{t('oc.tracking')}</span>
              <input className="input" value={tracking} onChange={(event) => setTracking(event.target.value)} maxLength={120} />
            </label>
            <div>
              <button type="submit" className="btn btn--primary" disabled={busy} data-testid="oc-ship-hand">
                {t('oc.recordShipped')}
              </button>
            </div>
          </form>
        )}
        <p className="card__hint">{t('oc.workstationLine')}</p>
      </div>
    </Drawer>
  );
}

/** "Add an order with a creator code": the slim form on the existing order create. */
function AddCreatorOrder({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { t, locale } = useSession();
  const listings = useApi<{ items: ListingView[] }>('/market/listings');
  const live = (listings.data?.items ?? []).filter((item) => item.status === 'ACTIVE' || item.status === 'PAUSED');
  const [form, setForm] = useState({ code: '', name: '', phone: '', address: '', district: '', listing: '', qty: '1' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const set = (key: keyof typeof form) => (event: { target: { value: string } }) => setForm((value) => ({ ...value, [key]: event.target.value }));

  async function submit(event: FormEvent) {
    event.preventDefault();
    const listing = live.find((item) => item.id === form.listing);
    if (!listing) return;
    setBusy(true);
    setError(null);
    try {
      await api.post('/orders', {
        phone: form.phone.trim(),
        customer_name: form.name.trim(),
        address: form.address.trim(),
        district: form.district.trim() || undefined,
        items: [{ product_id: listing.product_id, quantity: Math.max(1, Number(form.qty) || 1), unit_price_paisa: listing.display_price_paisa }],
        creator_code: form.code.trim(),
      });
      onDone();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Drawer title={t('oc.add')} onClose={onClose}>
      <form className="form" onSubmit={(event) => void submit(event)} data-testid="oc-add-form">
        {error ? <ErrorState error={error} /> : null}
        <label className="field">
          <span className="field__label">{t('oc.code')}</span>
          <input className="input" required value={form.code} onChange={set('code')} autoCapitalize="characters" maxLength={40} />
        </label>
        <label className="field">
          <span className="field__label">{t('oc.dealProduct')}</span>
          <select className="select" required value={form.listing} onChange={set('listing')}>
            <option value="">—</option>
            {live.map((item) => (
              <option key={item.id} value={item.id}>
                {(locale === 'bn' && item.title_bn) || item.title_en} · {formatPaisa(item.display_price_paisa, { locale })}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span className="field__label">{t('oc.qty')}</span>
          <input className="input" type="number" min={1} max={99} value={form.qty} onChange={set('qty')} />
        </label>
        <label className="field">
          <span className="field__label">{t('oc.customerName')}</span>
          <input className="input" required value={form.name} onChange={set('name')} maxLength={120} />
        </label>
        <label className="field">
          <span className="field__label">{t('oc.customerPhone')}</span>
          <input className="input" required inputMode="tel" value={form.phone} onChange={set('phone')} maxLength={20} />
        </label>
        <label className="field">
          <span className="field__label">{t('oc.address')}</span>
          <input className="input" required value={form.address} onChange={set('address')} maxLength={300} />
        </label>
        <label className="field">
          <span className="field__label">{t('oc.district')}</span>
          <input className="input" value={form.district} onChange={set('district')} maxLength={80} />
        </label>
        <div>
          <button type="submit" className="btn btn--primary" disabled={busy || !live.length}>
            {t('oc.addSubmit')}
          </button>
        </div>
      </form>
    </Drawer>
  );
}
