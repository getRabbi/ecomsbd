'use client';

import '@/lib/market-v2-register';
import '@/lib/network-screen-register';
import '@/lib/seller-register';
import '@/components/market-v2/market-v2.css';
import '@/components/studio/studio.css';
import '../seller.css';
import Link from 'next/link';
import { useState } from 'react';

import { Face } from '@/components/market-v2/Face';
import { PageHeader } from '@/components/shell';
import { Holding, Nothing, Pill, Thumb, useAddress, useSums, type PillTone } from '@/components/studio/parts';
import { ErrorState, PageSkeleton } from '@/components/ui';
import { api } from '@/lib/api';
import { downloadCsv } from '@/lib/download';
import { firstName } from '@/lib/market-v2';
import { errorMessage } from '@/lib/orders';
import { byHand, ordersCsv, placeOf, rangeOf, RANGES, STEPS, stepOf, type SellerOrder, type SellerOrders as Answer, type Step } from '@/lib/seller-orders';
import { useShop } from '@/lib/shop';
import { useApi, useDebounced } from '@/lib/useApi';

import { AddOrder, CallBuyer, OrderPanel, SendOrder } from './Panels';

export const STEP_TONE: Record<Step, PillTone> = { confirm: 'wait', ship: 'brand', way: 'plain', delivered: 'good', returned: 'bad', cancelled: 'plain' };
const PAGE = 25;
/** At most this many orders go in one file: 20 calls of 100. */
const FILE_PAGES = 20;

/** The pill and the button say what to do; the tile above says how many. */
export function useStepName() {
  const { t } = useSums();
  return (step: Step) => t(step === 'confirm' || step === 'ship' ? `s.ord.pill.${step}` : `s.ord.is.${step}`);
}

/**
 * Orders from creators (Orders.dc.html, PhoneOrders.dc.html, D20): the same steps and the same
 * endpoints as the Workstation, only for orders that a creator brought.
 */
export function SellerOrders() {
  const { t, num, count } = useSums();
  const { me, can } = useShop();
  const { params, go, open, close } = useAddress();
  const step = stepOf(params.get('status'));
  const range = rangeOf(params.get('range'));
  const creator = params.get('creator') ?? '';
  const [text, setText] = useState(params.get('q') ?? '');
  const q = useDebounced(text.trim(), 350);
  // The start of each page that was opened; empty = the first page of what is asked now.
  const asked = [step, range, creator, q].join('|');
  const [paging, setPaging] = useState<{ asked: string; cursors: string[] }>({ asked, cursors: [] });
  const cursors = paging.asked === asked ? paging.cursors : [];
  const query = { range, ...(step ? { status: step } : {}), ...(creator ? { creator } : {}), ...(q ? { q } : {}) };
  const cursor = cursors.at(-1);
  const orders = useApi<Answer>(me ? '/market/seller-orders' : null, { ...query, limit: PAGE, ...(cursor ? { cursor } : {}) });
  // Orders from an order page wait in the inbox until the shop has checked them.
  const drafts = useApi<{ ready: number; needs_info: number }>(can('order.write') ? '/chat-orders/summary' : null);
  const toCheck = (drafts.data?.ready ?? 0) + (drafts.data?.needs_info ?? 0);
  const [names, setNames] = useState<Answer['creators']>([]);
  const [error, setError] = useState<string | null>(null);
  const data = orders.data;
  // Only the first page brings the names of the filter.
  if (data?.creators.length && data.creators !== names) setNames(data.creators);
  if (!me) return <PageSkeleton />;
  const all = data ? Object.values(data.counts).reduce((sum, one) => sum + one.count, 0) : 0;
  const matched = data ? (step ? data.counts[step].count : all) : 0;
  const start = cursors.length * PAGE;
  const panel = params.get('order');
  const [doing, id] = [params.get('do'), panel];
  const picked = data?.items.find((order) => order.id === id);
  const shut = () => (params.get('do') ? go({ do: null, order: null }, 'replace') : close('order'));
  const done = () => {
    shut();
    orders.reload();
  };

  async function file() {
    setError(null);
    try {
      const rows: SellerOrder[] = [];
      let next: string | null = null;
      for (let page = 0; page < FILE_PAGES; page += 1) {
        const answer: Answer = await api.get<Answer>('/market/seller-orders', { ...query, limit: 100, ...(next ? { cursor: next } : {}) });
        rows.push(...answer.items);
        next = answer.next_cursor;
        if (!next) break;
      }
      const head = (['order', 'date', 'buyer', 'phone', 'place', 'product', 'by', 'price', 'earns', 'state'] as const).map((key) => t(`s.ord.col.${key}`));
      downloadCsv('ecomsbd-creator-orders.csv', ordersCsv(rows, head, (order) => t(`s.ord.is.${order.step}`)));
      if (next) setError(t('s.ord.csvCut', { count: count(rows.length) }));
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  async function finish(order: SellerOrder, status: 'DELIVERED' | 'RETURNED') {
    const { consignment_id: parcel } = await api.get<{ consignment_id: string | null }>(`/orders/${order.id}`);
    if (!parcel) throw new Error(t('oc.noParcel'));
    await api.post(`/consignments/${parcel}/outcome`, { status });
    orders.reload();
  }

  const actions = { open: (order: SellerOrder) => open('order', order.id), act: (order: SellerOrder, what: 'call' | 'send') => go({ order: order.id, do: what }, 'push') };
  return (
    <>
      <PageHeader
        title={t('s.ord.title')}
        subtitle={t('s.ord.sub')}
        actions={
          can('order.write') ? (
            <button type="button" className="sf-btn" onClick={() => open('add')} data-testid="orders-add">
              {t('s.ord.add')}
            </button>
          ) : null
        }
      />
      <div className="content">
        <div className="sf-page sl-orders" data-testid="creator-orders">
          {toCheck > 0 ? (
            <p className="sl-tocheck" role="status" data-testid="orders-to-check">
              {t('s.ord.inbox', { n: toCheck })}{' '}
              <Link href="/inbox" className="sf-link">
                {t('s.ord.inboxGo')}
              </Link>
            </p>
          ) : null}
          <div className="sl-steps" role="group" aria-label={t('oc.filter')}>
            {([null, ...STEPS] as const).map((key) => {
              const made = data ? (key ? data.counts[key].count : all) : null;
              const under = key === null ? t(`s.ord.range.${range}`) : key === 'delivered' ? <Sales data={data} /> : t(`s.ord.under.${key}`);
              return (
                <button key={key ?? 'all'} type="button" aria-pressed={step === key} data-step={key ?? 'all'} onClick={() => go({ status: key }, 'replace')}>
                  <span className="sf-wide">{t(key ? `s.ord.is.${key}` : 's.ord.all')}</span>
                  <span className="sf-narrow">{t(key ? `s.ord.short.${key}` : 's.ord.all')}</span>
                  <b>{made === null ? '' : count(made)}</b>
                  <small className="sf-wide">{under}</small>
                </button>
              );
            })}
          </div>
          <section className="sf-card sl-orderlist">
            <div className="sl-orderlist__filters">
              <input className="sf-input" type="search" value={text} placeholder={t('s.ord.search')} aria-label={t('s.ord.search')} onChange={(event) => setText(event.target.value)} data-testid="orders-search" />
              <select className="sf-input" aria-label={t('s.ord.col.by')} value={creator} onChange={(event) => go({ creator: event.target.value || null }, 'replace')}>
                <option value="">{t('s.ord.creators')}</option>
                {names.map((one) =>
                  one.handle ? (
                    <option key={one.handle} value={one.handle}>
                      {one.name ?? `@${one.handle}`}
                    </option>
                  ) : null,
                )}
                {creator && !names.some((one) => one.handle === creator) ? <option value={creator}>@{creator}</option> : null}
              </select>
              <select className="sf-input" aria-label={t('s.ord.range')} value={range} onChange={(event) => go({ range: event.target.value === '30' ? null : event.target.value }, 'replace')}>
                {RANGES.map((value) => (
                  <option key={value} value={value}>
                    {t(`s.ord.range.${value}`)}
                  </option>
                ))}
              </select>
              <button type="button" className="sf-btn sf-wide" disabled={!matched} onClick={() => void file()} data-testid="orders-csv">
                {t('s.ord.csv')}
              </button>
            </div>
            {error ? (
              <p className="sf-bad" role="alert">
                {error}
              </p>
            ) : null}
            {orders.error && !data ? <ErrorState error={orders.error} onRetry={orders.reload} /> : null}
            {!data && !orders.error ? <Holding height={420} /> : null}
            {data && !data.items.length ? (
              // Asked for something, or older orders exist outside the period: it is only the filter.
              step || creator || q || data.creators.length ? (
                <Nothing title={t('s.ord.noneHere')} hint={t('s.ord.noneHereHint')} />
              ) : (
                <Nothing title={t('s.ord.none')} hint={t('s.ord.noneHint')} />
              )
            ) : null}
            {data?.items.length ? <Rows items={data.items} actions={actions} /> : null}
            {data && matched > data.items.length ? (
              <div className="sl-pager">
                <span className="sf-soft">{t('s.ord.shown', { from: num(start + 1), to: num(start + data.items.length), all: count(matched) })}</span>
                {cursors.length ? (
                  <button type="button" className="sf-btn" onClick={() => setPaging({ asked, cursors: cursors.slice(0, -1) })}>
                    {t('s.ord.prev')}
                  </button>
                ) : null}
                {data.next_cursor ? (
                  <button type="button" className="sf-btn" onClick={() => setPaging({ asked, cursors: [...cursors, data.next_cursor!] })} data-testid="orders-next">
                    {t('s.ord.next')}
                  </button>
                ) : null}
              </div>
            ) : null}
          </section>
          <p className="sf-soft">{t('s.ord.foot')}</p>
        </div>
      </div>
      {id ? (
        <ById id={id} row={picked} ready={Boolean(data || orders.error)}>
          {(order) =>
            doing === 'call' && order.step === 'confirm' ? (
              <CallBuyer order={order} onClose={shut} onDone={done} />
            ) : doing === 'send' && order.step === 'ship' ? (
              <SendOrder order={order} onClose={shut} onDone={done} />
            ) : (
              <OrderPanel order={order} onClose={shut} onAct={(what) => go({ do: what }, 'replace')} onFinish={(status) => finish(order, status)} />
            )
          }
        </ById>
      ) : null}
      {params.get('add') === '1' ? (
        <AddOrder
          onClose={() => close('add')}
          onDone={() => {
            close('add');
            orders.reload();
          }}
        />
      ) : null}
    </>
  );
}

function Sales({ data }: { data: Answer | null }) {
  const { money } = useSums();
  return <>{data ? money(data.counts.delivered.sales_paisa) : ''}</>;
}

/** An order from a link (the search, a notification) that the list does not show now. */
function ById({ id, row, ready, children }: { id: string; row: SellerOrder | undefined; ready: boolean; children: (order: SellerOrder) => React.ReactNode }) {
  const one = useApi<Answer>(!row && ready ? '/market/seller-orders' : null, { order: id, range: 'all', limit: 1 });
  const order = row ?? one.data?.items.find((item) => item.id === id);
  return order ? <>{children(order)}</> : null;
}

interface Actions {
  open: (order: SellerOrder) => void;
  act: (order: SellerOrder, what: 'call' | 'send') => void;
}

function Rows({ items, actions }: { items: SellerOrder[]; actions: Actions }) {
  const { t, money, num, when } = useSums();
  const stepName = useStepName();
  return (
    <table className="sl-table sl-ordertable" data-testid="orders">
      <thead>
        <tr>
          {(['order', 'buyer', 'product', 'by', 'price', 'earns', 'state'] as const).map((key) => (
            <th key={key} scope="col">
              {t(`s.ord.col.${key}`)}
            </th>
          ))}
          <th scope="col">
            <span className="sf-hidden">{t('oc.col.action')}</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {items.map((order) => {
          const name = order.creator.name ? firstName(order.creator.name) : `@${order.creator.handle ?? ''}`;
          return (
            <tr key={order.id} data-step={order.step} data-testid="order-row">
              <th scope="row" className="sl-o-number">
                <b>{order.order_number}</b>
                <small>{when(order.created_at)}</small>
              </th>
              <td className="sl-o-buyer">
                <b>{order.buyer ?? num(order.phone_masked ?? '')}</b>
                <small>{placeOf(order)}</small>
              </td>
              <td className="sl-o-product">
                <span>
                  <Thumb url={order.image_url} name={order.product ?? ''} size={42} />
                  <span>
                    {order.product}
                    {order.quantity > 1 || order.more ? <small>{[order.quantity > 1 ? t('s.ord.times', { n: order.quantity }) : null, order.more ? t('s.ord.andMore', { n: order.more }) : null].filter(Boolean).join(', ')}</small> : null}
                  </span>
                </span>
              </td>
              <td className="sl-o-by">
                <span className="sf-wide">
                  <Face name={order.creator.name ?? '?'} url={order.creator.avatar_url ?? null} size={28} />
                  {name}
                </span>
                <span className="sf-narrow">
                  {order.commission_paisa === null ? t('s.ord.broughtOnly', { name }) : order.commission_paisa ? t('s.ord.brought', { name, sum: money(order.commission_paisa) }) : t('s.ord.broughtNone', { name })}
                </span>
              </td>
              <td className="sl-o-price">{money(order.price_paisa)}</td>
              <td className="sl-o-earns">{order.commission_paisa === null ? '' : money(order.commission_paisa)}</td>
              <td className="sl-o-state">
                <Pill tone={STEP_TONE[order.step]}>{stepName(order.step)}</Pill>
              </td>
              <td className="sl-o-act">
                <OrderButton order={order} actions={actions} />
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/** The one thing to do with this order now. */
function OrderButton({ order, actions }: { order: SellerOrder; actions: Actions }) {
  const { t } = useSums();
  const { can } = useShop();
  const about = (text: string) => `${text}: ${order.order_number}`;
  if (order.step === 'confirm' && can('order.write')) {
    return (
      <button type="button" className="sf-btn sf-btn--main" aria-label={about(t('s.ord.do.confirm'))} onClick={() => actions.act(order, 'call')} data-testid="order-confirm">
        <span className="sf-wide">{t('s.ord.do.confirm')}</span>
        <span className="sf-narrow">{t('s.ord.do.call')}</span>
      </button>
    );
  }
  if (order.step === 'ship' && can('order.book')) {
    return (
      <button type="button" className="sf-btn sf-btn--soft" aria-label={about(t('s.ord.do.send'))} onClick={() => actions.act(order, 'send')} data-testid="oc-ship">
        {t('s.ord.do.send')}
      </button>
    );
  }
  if (byHand(order) && can('order.book')) {
    return (
      <button type="button" className="sf-btn sf-btn--soft" aria-label={about(t('s.ord.do.delivered'))} onClick={() => actions.open(order)} data-testid="oc-delivered">
        {t('s.ord.do.open')}
      </button>
    );
  }
  return (
    <button type="button" className="sf-btn" aria-label={about(t('s.ord.do.open'))} onClick={() => actions.open(order)}>
      {t('s.ord.do.open')}
    </button>
  );
}
