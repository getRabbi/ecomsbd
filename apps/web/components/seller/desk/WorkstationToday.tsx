'use client';

import '@/lib/seller-register';
import '@/components/studio/studio.css';
import '../seller.css';
import dynamic from 'next/dynamic';
import Link from 'next/link';

import { AutopilotCard } from '@/components/AutopilotCard';
import { Icon } from '@/components/icons';
import { Face } from '@/components/market-v2/Face';
import { PageHeader } from '@/components/shell';
import { Holding, Nothing, Panel, Pill, useAddress, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { WhenNear } from '@/components/WhenNear';
import { courierName } from '@/lib/couriers';
import { firstName } from '@/lib/market-v2';
import { TOOLS } from '@/lib/nav';
import { placeOf } from '@/lib/seller-orders';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';
import { asSellerOrder, buyerPast, fromWhere, type CallOrder, type CourierCash, type WorkstationDay } from '@/lib/workstation';

import { DayChecks } from './DayChecks';
import { ToolLinks } from './Tools';

const CallBuyer = dynamic(() => import('../orders/Panels').then((m) => m.CallBuyer), { ssr: false });

/** The eight tools of the design; the rest is one click away. */
const FIRST_TOOLS = ['/returns', '/procurement', '/campaigns', '/automation', '/network', '/integrations', '/expenses', '/developers'];

/**
 * The Workstation's first screen (Workstation.dc.html, D21): where every order stands, who
 * to call first, the cash each courier holds. One call for all three.
 */
export function WorkstationToday() {
  const { t } = useSums();
  const { can, permissions } = useShop();
  const { params, open, close } = useAddress();
  const orders = can('order.view');
  const day = useApi<WorkstationDay>(orders ? '/workstation/today' : null);
  const data = day.data;
  const calling = data?.call_first.find((order) => order.id === params.get('call'));
  return (
    <>
      <PageHeader
        title={t('nav.g.today')}
        subtitle={t('s.desk.sub')}
        actions={
          can('order.write') ? (
            <Link className="sf-btn sf-btn--main" href="/orders?new=1">
              {t('s.desk.add')}
            </Link>
          ) : null
        }
      />
      <div className="content">
        <div className="sf-page sl-desk">
          {permissions && !orders ? <p className="sf-soft">{t('s.desk.locked')}</p> : null}
          {day.error && !data ? <ErrorState error={day.error} onRetry={day.reload} /> : null}
          {orders && !data && !day.error ? <Holding height={560} /> : null}
          {data ? (
            <>
              <Steps day={data} />
              <div className="sl-desk__two">
                <Calls day={data} onCall={(order) => open('call', order.id)} />
                {data.cash ? <Cash rows={data.cash} /> : null}
              </div>
            </>
          ) : null}
          <AutopilotCard />
          <WhenNear>
            <DayChecks />
          </WhenNear>
          <Panel
            title={t('nav.moreTools')}
            aside={
              <Link className="sf-link" href="/dashboard/tools">
                {t('s.desk.allTools')}
              </Link>
            }
          >
            <ToolLinks items={TOOLS.flatMap((group) => group.items).filter((tool) => FIRST_TOOLS.includes(tool.href)).sort((a, b) => FIRST_TOOLS.indexOf(a.href) - FIRST_TOOLS.indexOf(b.href))} />
          </Panel>
        </div>
      </div>
      {calling ? (
        <CallBuyer
          order={asSellerOrder(calling)}
          onClose={() => close('call')}
          onDone={() => {
            close('call');
            day.reload();
          }}
        />
      ) : null}
    </>
  );
}

/** New, to pack, to hand over, on the way, delivered today: a count, what is wrong with it, the way in. */
function Steps({ day }: { day: WorkstationDay }) {
  const { t, count, money } = useSums();
  const { steps } = day;
  const tiles = [
    { key: 'new', n: steps.new.count, note: steps.new.waiting ? t('s.desk.waiting', { n: steps.new.waiting, hours: day.waiting_hours }) : null },
    { key: 'pack', n: steps.pack.count, note: steps.pack.short ? t('s.desk.short', { n: steps.pack.short }) : null },
    { key: 'hand', n: steps.hand.count, note: steps.hand.count ? t('s.desk.noCourier') : null },
    { key: 'way', n: steps.way.count, note: steps.way.stuck ? t('s.desk.stuck', { n: steps.way.stuck }) : null },
    { key: 'today', n: steps.today.count, note: steps.today.count ? money(steps.today.cod_paisa) : null },
  ] as const;
  return (
    <ol className="sl-flow" aria-label={t('s.desk.flow')} data-testid="order-flow">
      {tiles.map(({ key, n, note }) => (
        <li key={key} data-now={key === 'new' && n > 0}>
          <span>{t(`s.desk.step.${key}`)}</span>
          <b>{count(n)}</b>
          <small>{note}</small>
          {n > 0 ? <Link href={`/orders?desk=${key === 'way' && steps.way.stuck ? 'stuck' : key}`}>{t(key === 'way' && steps.way.stuck ? 's.desk.do.stuck' : `s.desk.do.${key}`)}</Link> : null}
        </li>
      ))}
    </ol>
  );
}

function Calls({ day, onCall }: { day: WorkstationDay; onCall: (order: CallOrder) => void }) {
  const { t, money, num, when } = useSums();
  const { can } = useShop();
  const rows = day.call_first;
  return (
    <Panel
      className="sl-calls"
      title={t('s.desk.calls')}
      testId="call-first"
      aside={
        day.steps.new.count > rows.length ? (
          <Link className="sf-link" href="/orders?desk=new">
            {t('s.desk.allNew', { n: day.steps.new.count })}
          </Link>
        ) : null
      }
    >
      {rows.length ? (
        <table className="sl-table sl-calltable">
          <thead>
            <tr>
              {(['order', 'buyer', 'from', 'risk', 'collect'] as const).map((key) => (
                <th key={key} scope="col">
                  {t(`s.desk.col.${key}`)}
                </th>
              ))}
              <th scope="col">
                <span className="sf-hidden">{t('oc.col.action')}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((order) => {
              const past = buyerPast(order);
              return (
                <tr key={order.id} data-testid="call-row">
                  <th scope="row">
                    <b>{num(order.order_number)}</b>
                    <small>{when(order.created_at)}</small>
                  </th>
                  <td>
                    <b>{order.buyer ?? num(order.phone_masked ?? '')}</b>
                    <small>{placeOf(order)}</small>
                  </td>
                  <td>
                    {order.creator ? (
                      <span className="sl-calltable__by">
                        <Face name={order.creator.name ?? '?'} url={order.creator.avatar_url ?? null} size={28} />
                        {order.creator.name ? firstName(order.creator.name) : `@${order.creator.handle ?? ''}`}
                      </span>
                    ) : (
                      t(`s.desk.from.${fromWhere(order.channel)}`)
                    )}
                  </td>
                  <td>
                    <Pill tone={past.tone}>{t(`s.desk.past.${past.key}`, { n: past.n, all: past.all })}</Pill>
                  </td>
                  <td>{money(order.cod_paisa)}</td>
                  <td>
                    {can('order.write') ? (
                      <button type="button" className="sf-btn sf-btn--main" onClick={() => onCall(order)} aria-label={`${t('s.ord.do.call')}: ${order.order_number}`} data-testid="call-open">
                        {t('s.ord.do.call')}
                      </button>
                    ) : null}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : (
        <Nothing title={t('s.desk.noCalls')} hint={t(day.steps.new.count ? 's.desk.oldCalls' : 's.desk.noCallsHint')} />
      )}
    </Panel>
  );
}

function Cash({ rows }: { rows: CourierCash[] }) {
  const { t, money } = useSums();
  const { can } = useShop();
  const most = Math.max(1, ...rows.map((row) => row.paisa));
  return (
    <Panel className="sl-cash" title={t('s.desk.cash')} testId="courier-cash">
      {rows.length ? (
        <>
          <strong className="sl-cash__sum">{money(rows.reduce((sum, row) => sum + row.paisa, 0))}</strong>
          <ul>
            {rows.map((row) => (
              <li key={row.courier} data-late={row.late_paisa > 0}>
                <span>
                  <b>{courierName(row.courier)}</b>
                  <b>{money(row.paisa)}</b>
                </span>
                <i aria-hidden="true">
                  <i style={{ width: `${Math.max(3, Math.round((row.paisa * 100) / most))}%` }} />
                </i>
                <small>{row.late_paisa ? t('s.desk.late', { sum: money(row.late_paisa), n: row.days }) : t('s.desk.parcels', { n: row.parcels })}</small>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <Nothing title={t('s.desk.noCash')} hint={t('s.desk.noCashHint')} />
      )}
      {can('money.reconcile') && rows.length ? (
        <Link className="sf-btn sf-btn--wide" href="/reconciliation">
          <Icon name="reconcile" size={18} />
          {t('nav.reconciliation')}
        </Link>
      ) : null}
    </Panel>
  );
}
