'use client';

// The money steps' own words.
import '@/lib/network-screen-register';
import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';

import { toast } from '@/components/glass/toast';
import { ErrorState } from '@/components/ui';
import { shareText } from '@/lib/earnings-chart';
import type { StringKey } from '@/lib/i18n';
import { daysUntil, explainLine, shareLink, type AttributedOrder } from '@/lib/market-deals';
import { parcelOf, stepOf, type Parcel, type PipelineKey } from '@/lib/studio-home';
import { SHOWN, useApi } from '@/lib/useApi';

import { Holding, Nothing, Panel, Pill, Thumb, useSums, useTitle, type PillTone } from './parts';

interface LinkRow {
  contract_id: string;
  listing_id: string;
  status: string;
  /** `null`: the clicks of that time are not kept. */
  clicks: number | null;
  orders: number;
  delivered: number;
  returned: number;
  on_the_way: number;
  earned_paisa: number;
  title_en: string | null;
  title_bn: string | null;
  image_url: string | null;
  seller_name: string;
  path: string | null;
  code: string | null;
}

interface LinksAnswer {
  items: LinkRow[];
  totals: { links: number; clicks: number | null; orders: number; delivered: number; returned: number; on_the_way: number; earned_paisa: number };
  more: boolean;
}

const STEPS = ['all', 'way', 'hold', 'due', 'paid'] as const;

/** What the links brought, link by link, and the orders one by one (never the customer). */
export function LinksOrders({
  step,
  onStep,
  jump,
  disputes,
  onClaim,
}: {
  step: PipelineKey | null;
  onStep: (step: PipelineKey | null) => void;
  /** Came by a money step: straight to the orders. */
  jump: boolean;
  disputes: boolean;
  onClaim: () => void;
}) {
  const links = useApi<LinksAnswer>('/market/earnings/links', { range: 'all' }, SHOWN);
  return (
    <div className="sf-block">
      {links.error && !links.data ? <ErrorState error={links.error} onRetry={links.reload} /> : null}
      {!links.data && !links.error ? <Holding height={420} /> : null}
      {links.data ? (
        <>
          {links.data.totals.links ? <Numbers totals={links.data.totals} /> : null}
          <Links answer={links.data} />
        </>
      ) : null}
      <Orders step={step} onStep={onStep} jump={jump && (links.data !== null || Boolean(links.error))} disputes={disputes} onClaim={onClaim} />
    </div>
  );
}

function Numbers({ totals }: { totals: LinksAnswer['totals'] }) {
  const { t, money, num, count } = useSums();
  const ofClicks = shareText(totals.orders, totals.clicks);
  const ofOrders = shareText(totals.delivered, totals.orders);
  const boxes: [string, string, string][] = [
    [t('se.clicks'), totals.clicks === null ? '—' : count(totals.clicks), totals.clicks === null ? t('se.clicksUnknown') : t('se.clicksFrom', { n: totals.links })],
    [t('se.orders'), count(totals.orders), ofClicks ? t('se.ofClicks', { pct: num(ofClicks) }) : ''],
    [t('se.deliveredHead'), count(totals.delivered), ofOrders ? t('se.ofOrders', { pct: num(ofOrders) }) : ''],
    [t('se.commission'), money(totals.earned_paisa), t('se.fromDelivered')],
  ];
  return (
    <Panel testId="link-numbers">
      <dl className="sf-numbers">
        {boxes.map(([name, value, sub]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>
              <b>{value}</b>
              <span className="sf-soft">{sub}</span>
            </dd>
          </div>
        ))}
      </dl>
      {totals.orders ? (
        <>
          <div className="sf-split" aria-hidden="true">
            {totals.delivered ? <span data-teal="" style={{ flexGrow: totals.delivered }} /> : null}
            {totals.on_the_way ? <span style={{ flexGrow: totals.on_the_way }} /> : null}
            {totals.returned ? <span data-grey="" style={{ flexGrow: totals.returned }} /> : null}
          </div>
          <p className="sf-keys">
            <span>
              <i className="sf-dot sf-dot--teal" aria-hidden="true" />
              {t('se.k.delivered', { n: totals.delivered })}
            </span>
            <span>
              <i className="sf-dot" aria-hidden="true" />
              {t('se.k.way', { n: totals.on_the_way })}
            </span>
            <span>
              <i className="sf-dot sf-dot--grey" aria-hidden="true" />
              {t('se.k.returned', { n: totals.returned })}
            </span>
          </p>
        </>
      ) : null}
    </Panel>
  );
}

function Links({ answer }: { answer: LinksAnswer }) {
  const { t, money, count } = useSums();
  const titleOf = useTitle();
  const heads = ['product', 'clicks', 'orders', 'delivered', 'returned', 'way', 'earned'] as const;
  const headText = { product: 'se.col.product', clicks: 'se.clicks', orders: 'se.orders', delivered: 'se.deliveredHead', returned: 'se.col.returned', way: 'se.col.way', earned: 'se.col.earned' } as const;

  async function copy(row: LinkRow) {
    const code = row.path?.split('/').pop();
    if (!code) return;
    try {
      await navigator.clipboard.writeText(shareLink(code));
      toast(t('se.copied'));
    } catch {
      // The browser refused the clipboard: the deal's page shows the link to copy by hand.
      toast(shareLink(code));
    }
  }

  return (
    <Panel title={t('se.links')} testId="link-list">
      {answer.items.length ? (
        <div className="sf-list sf-list--links" role="table" aria-label={t('se.links')}>
          <div className="sf-row sf-row--head" role="row">
            {heads.map((key) => (
              <span key={key} role="columnheader">
                {t(headText[key])}
              </span>
            ))}
            <span role="columnheader">
              <span className="sf-hidden">{t('se.copy')}</span>
            </span>
          </div>
          {answer.items.map((row) => {
            const name = titleOf(row);
            const vars = { orders: count(row.orders), delivered: count(row.delivered) };
            return (
              <div key={row.contract_id} className="sf-row" role="row">
                <span role="cell" className="sf-what">
                  <Thumb url={row.image_url} name={name} />
                  <span className="sf-grow">
                    <b>{name}</b>
                    <span className="sf-soft">{row.code ? t('se.codeOf', { shop: row.seller_name, code: row.code }) : t('se.linkOf', { shop: row.seller_name })}</span>
                    <span className="sf-soft sf-narrow">
                      {row.clicks === null ? t('se.linkLineShort', vars) : t('se.linkLine', { clicks: count(row.clicks), ...vars })}
                    </span>
                  </span>
                </span>
                <span role="cell" className="sf-c-count">
                  {row.clicks === null ? '—' : count(row.clicks)}
                </span>
                <span role="cell" className="sf-c-count">
                  {count(row.orders)}
                </span>
                <span role="cell" className="sf-c-count">
                  {count(row.delivered)}
                </span>
                <span role="cell" className="sf-c-count">
                  {count(row.returned)}
                </span>
                <span role="cell" className="sf-c-count">
                  {count(row.on_the_way)}
                </span>
                <b role="cell" className="sf-c-earned">
                  {money(row.earned_paisa)}
                </b>
                <span role="cell" className="sf-c-copy">
                  {row.path ? (
                    <button type="button" className="sf-btn sf-btn--soft" onClick={() => void copy(row)} aria-label={t('se.copyName', { name })}>
                      {t('se.copy')}
                    </button>
                  ) : null}
                </span>
              </div>
            );
          })}
        </div>
      ) : (
        <Nothing title={t('se.linksNone')} hint={t('se.linksNoneHint')}>
          <Link className="sf-btn sf-btn--main" href="/studio/opportunities">
            {t('se.findProduct')}
          </Link>
        </Nothing>
      )}
      {answer.more ? <p className="sf-soft">{t('se.moreLinks', { n: answer.items.length })}</p> : null}
    </Panel>
  );
}

const PARCEL_TONE: Record<Parcel, PillTone> = { delivered: 'good', courier: 'brand', returned: 'plain', cancelled: 'plain', lost: 'bad', waiting: 'plain' };

function Orders({ step, onStep, jump, disputes, onClaim }: { step: PipelineKey | null; onStep: (step: PipelineKey | null) => void; jump: boolean; disputes: boolean; onClaim: () => void }) {
  const { t, num } = useSums();
  const orders = useApi<{ items: AttributedOrder[]; next_offset?: number | null }>('/market/attributions');
  const place = useRef<HTMLDivElement>(null);
  const settled = orders.data !== null;
  useEffect(() => {
    // Once the cards above have their height, or the page would move on from the orders.
    if (jump && settled) place.current?.scrollIntoView({ block: 'start' });
  }, [jump, settled]);
  const all = orders.data?.items ?? [];
  const shown = all.filter((order) => step === null || order.commissions.some((row) => stepOf(row.state) === step));
  return (
    <div ref={place} className="sf-jump">
      <Panel
        title={t('earn.orders')}
        testId="link-orders"
        aside={
          <button type="button" className="sf-link sf-wide" onClick={onClaim}>
            {t('se.claimMissing')}
          </button>
        }
      >
        {orders.error && !orders.data ? <ErrorState error={orders.error} onRetry={orders.reload} /> : null}
        {!orders.data && !orders.error ? <Holding height={240} /> : null}
        {all.length ? (
          <div className="sf-chips" role="group" aria-label={t('earn.orders')} data-testid="earn-steps">
            {STEPS.map((key) => (
              <button key={key} type="button" aria-pressed={(step ?? 'all') === key} onClick={() => onStep(key === 'all' ? null : key)}>
                {t(key === 'all' ? 'st.ordersAll' : `st.step.${key}`)}
              </button>
            ))}
          </div>
        ) : null}
        {orders.data && !all.length ? <Nothing title={t('earn.ordersEmpty')} /> : null}
        {all.length && !shown.length ? <Nothing title={t('st.ordersNone')} /> : null}
        {shown.length ? (
          <div className="sf-list sf-list--orders" role="table" aria-label={t('earn.orders')}>
            <div className="sf-row sf-row--head" role="row">
              {(['order', 'product', 'parcel', 'money'] as const).map((key) => (
                <span key={key} role="columnheader">
                  {t(`se.col.${key}`)}
                </span>
              ))}
              <span role="columnheader">{t('se.commission')}</span>
              <span role="columnheader">
                <span className="sf-hidden">{t('se.details')}</span>
              </span>
            </div>
            {shown.map((order) => (
              <OrderRow key={order.id} order={order} disputes={disputes} />
            ))}
          </div>
        ) : null}
        {orders.data?.next_offset ? <p className="sf-soft">{t('st.ordersAll')}: {num(all.length)}+</p> : null}
        <button type="button" className="sf-btn sf-btn--wide sf-narrow" onClick={onClaim}>
          {t('se.claimMissing')}
        </button>
      </Panel>
    </div>
  );
}

function OrderRow({ order, disputes }: { order: AttributedOrder; disputes: boolean }) {
  const { t, money, num, day } = useSums();
  const [open, setOpen] = useState(false);
  const parcel = parcelOf(order.last_consignment_status);
  const main = order.commissions[0];
  const sum = order.commissions.reduce((total, row) => total + (row.state === 'VOID' ? 0 : row.net_to_creator_paisa), 0);
  const step = main ? stepOf(main.state) : null;
  const state = !main
    ? t('se.m.void')
    : main.state === 'EARNED' && main.hold_until
      ? t('se.m.hold', { date: day(main.hold_until) })
      : main.state === 'RELEASED' || main.state === 'PAID_OUT'
        ? t('se.m.available')
        : t(step === 'way' ? 'se.m.estimate' : step === 'due' ? 'se.m.due' : step === 'paid' ? 'se.m.paid' : step === 'hold' ? 'se.st.on_hold.plain' : 'se.m.void');
  const goods = order.items.map((item) => (item.qty > 1 ? `${item.name} × ${num(item.qty)}` : item.name)).join(', ');
  const why = order.commissions.flatMap((row) => [
    ...(row.estimate ? [t('earn.estimateWhy')] : []),
    ...(row.hold_until && row.state === 'EARNED' ? [t('earn.releaseIn', { n: daysUntil(row.hold_until) })] : []),
    ...(row.void_reason ? [t('earn.voidWhy', { reason: row.void_reason })] : []),
    ...row.explain.map((entry) => explainLine(entry, (key, vars) => t(key as StringKey, vars), money)),
  ]);
  return (
    <div className="sf-row" role="row" data-open={open || undefined}>
      <span role="cell" className="sf-c-order">
        <b>{order.order_number}</b>
        <span className="sf-soft">{[day(order.order_created_at), order.district].filter(Boolean).join(', ')}</span>
      </span>
      <span role="cell" className="sf-c-goods">
        {goods}
      </span>
      <span role="cell" className="sf-c-parcel">
        <Pill tone={PARCEL_TONE[parcel]}>{t(`se.p.${parcel}`)}</Pill>
      </span>
      <span role="cell" className="sf-c-money sf-soft">
        {state}
      </span>
      <b role="cell" className="sf-c-sum">
        {money(sum)}
      </b>
      <span role="cell" className="sf-c-more">
        <button type="button" className="sf-link" aria-expanded={open} aria-label={`${t('se.details')}, ${order.order_number}`} onClick={() => setOpen(!open)}>
          {t('se.details')}
        </button>
      </span>
      {open ? (
        <div role="cell" className="sf-c-why">
          <ul>
            {why.map((text, index) => (
              <li key={index}>{text}</li>
            ))}
          </ul>
          {disputes && main ? (
            <Link className="sf-link" href={`/studio/earnings?tab=claims&commission=${main.id}`}>
              {t('dispute.openShort')}
            </Link>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
