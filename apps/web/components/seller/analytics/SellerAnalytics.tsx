'use client';

import '@/lib/market-v2-register';
import '@/lib/seller-register';
import '@/components/market-v2/market-v2.css';
import '@/components/studio/studio.css';
import '../seller.css';
import Link from 'next/link';
import { useState } from 'react';

import { creatorHref } from '@/components/market-v2/CreatorCardV2';
import { Face } from '@/components/market-v2/Face';
import { SellerChart } from '@/components/seller/SellerChart';
import { PageHeader } from '@/components/shell';
import { Holding, Nothing, Panel, Pill, Switch, useAddress, useSums, useTitle, type PillTone } from '@/components/studio/parts';
import { SidePanel } from '@/components/studio/SidePanel';
import { ErrorState } from '@/components/ui';
import { busiestCell, csvPath, PERIODS, readPeriod, reportPath, SLOTS, SORT_KEYS, sortCreators, WEEKDAYS, type CreatorPanel, type CreatorRow, type Period, type SortKey, type SplitRow } from '@/lib/analytics';
import { download } from '@/lib/api';
import type { ListingView } from '@/lib/market';
import { firstName } from '@/lib/market-v2';
import { errorMessage } from '@/lib/orders';
import { cardsOf, heat, METRICS, metricOf, moved, others, pointsOf, share, SLOT_START, stepsOf, VIEWS, type DailyReport, type Metric, type View } from '@/lib/seller-analytics';
import type { SellerKey } from '@/lib/seller-strings';
import { useApi } from '@/lib/useApi';

const CHIP_TONE: Record<CreatorRow['chip'], PillTone> = { STAR: 'good', PROMISING: 'good', STEADY: 'plain', CHECK_RETURNS: 'wait', TOO_EARLY: 'plain' };

/** Whole per cent in the reader's digits; a dash when there is nothing to divide. */
function useRates() {
  const { t, num } = useSums();
  return {
    rate: (bps: number | null) => (bps === null ? t('s.an.none') : `${num(Math.round(bps / 100))}%`),
    back: (x100: number | null) => (x100 === null ? t('s.an.none') : `৳${num((x100 / 100).toFixed(2))}`),
  };
}

/** Analytics (Analytics.dc.html, PhoneAnalytics.dc.html): what creators bring the shop. */
export function SellerAnalytics() {
  const { t, num } = useSums();
  const { params, go, open, close } = useAddress();
  const title = useTitle();
  const days = readPeriod(params.get('days'));
  const listing = params.get('listing');
  const creator = params.get('creator');
  const report = useApi<DailyReport>(reportPath(days, listing));
  const products = useApi<{ items: ListingView[] }>('/market/listings');
  const [error, setError] = useState<string | null>(null);
  const data = report.data;
  const items = products.data?.items ?? [];
  const file = () => {
    setError(null);
    download(csvPath(days, listing), `ecomsbd-analytics-${days}d.csv`).catch((caught: unknown) => setError(errorMessage(caught)));
  };
  return (
    <>
      <PageHeader
        title={t('an.title')}
        subtitle={t('s.an.sub')}
        actions={<Switch label={t('s.an.period')} value={String(days)} onChange={(value) => go({ days: value === '30' ? null : value }, 'replace')} options={PERIODS.map((n) => ({ value: String(n), label: t('s.an.days', { n }) }))} testId="analytics-period" />}
      />
      <div className="content">
        <div className="sf-page sl-an" data-testid="seller-analytics">
          <p className="sf-soft">{t('s.an.scope')}</p>
          {items.length > 1 || listing ? (
            <select className="sf-input sl-an__product" value={listing ?? ''} aria-label={t('s.an.product')} onChange={(event) => go({ listing: event.target.value || null }, 'replace')}>
              <option value="">{t('s.an.all')}</option>
              {items.map((one) => (
                <option key={one.id} value={one.id}>
                  {title(one)}
                </option>
              ))}
            </select>
          ) : null}
          {error ? (
            <p className="sf-bad" role="alert">
              {error}
            </p>
          ) : null}
          {report.error && !data ? <ErrorState error={report.error} onRetry={report.reload} /> : null}
          {!data && !report.error ? <Holding height={520} /> : null}
          {data?.empty ? <FirstOrder hasProduct={items.length > 0} known={Boolean(products.data)} /> : null}
          {data && !data.empty ? <Report data={data} days={days} onFile={file} onCreator={(id) => open('creator', id)} /> : null}
          {data && creator ? <CreatorPanelView id={creator} row={data.creators.find((one) => one.creator_tenant_id === creator) ?? null} days={days} onClose={() => close('creator')} back={`${t('an.title')}, ${num(days)}`} /> : null}
        </div>
      </div>
    </>
  );
}

function Report({ data, days, onFile, onCreator }: { data: DailyReport; days: Period; onFile: () => void; onCreator: (id: string) => void }) {
  const [metric, setMetric] = useState<Metric>('sales');
  return (
    <>
      <Numbers data={data} metric={metric} onMetric={setMetric} />
      <div className="sl-an__two" data-wide="first">
        <Chart data={data} days={days} metric={metric} />
        <Funnel data={data} />
      </div>
      <Cards data={data} days={days} onCreator={onCreator} />
      <Creators rows={data.creators} onFile={onFile} onPick={onCreator} />
      <div className="sl-an__two">
        <Where rows={data.splits.district} note={data.splits.district_note} />
        <When cells={data.heatmap.cells} best={data.heatmap.best} />
      </div>
      <More data={data} />
    </>
  );
}

function useMoved() {
  const { t, num } = useSums();
  return (now: number, before: number) => {
    const change = moved(now, before);
    if (change === null) return { text: t('s.an.noBefore'), tone: 'plain' };
    if (change === 0) return { text: t('s.an.same'), tone: 'plain' };
    return { text: t(change > 0 ? 's.an.up' : 's.an.down', { pct: num(Math.abs(change)) }), tone: change > 0 ? 'good' : 'bad' };
  };
}

/** The five numbers. The first three choose what the chart shows; on a phone the chosen one is in the chart. */
function Numbers({ data, metric, onMetric }: { data: DailyReport; metric: Metric; onMetric: (metric: Metric) => void }) {
  const { t, money, count } = useSums();
  const { rate, back } = useRates();
  const change = useMoved();
  const now = data.current;
  return (
    <div className="sl-nums">
      {METRICS.map((one) => {
        const value = metricOf(now, one);
        const note = change(value, metricOf(data.previous, one));
        return (
          <button key={one} type="button" aria-pressed={metric === one} onClick={() => onMetric(one)} data-testid={`an-${one}`}>
            <span>{t(`s.an.${one}`)}</span>
            <b>{one === 'orders' ? count(value) : money(value)}</b>
            {/* More commission is neither good nor bad: it follows the sales. */}
            <small data-tone={one === 'commission' ? 'plain' : note.tone}>{note.text}</small>
          </button>
        );
      })}
      <div>
        <span>{t('s.an.arrived')}</span>
        <b>{rate(now.delivery_rate_bps)}</b>
        <small>{data.other_orders_rate_bps === null ? t('s.an.backN', { n: now.returned }) : t('s.an.other', { pct: rate(data.other_orders_rate_bps) })}</small>
      </div>
      <div>
        <span>{t('s.an.per')}</span>
        <b>{back(now.back_per_taka_x100)}</b>
        <small>{t('s.an.perHint')}</small>
      </div>
    </div>
  );
}

function Chart({ data, days, metric }: { data: DailyReport; days: Period; metric: Metric }) {
  const { t, money, count, day: dayShort, dayMonth } = useSums();
  const [view, setView] = useState<View>('total');
  const change = useMoved();
  const weekly = days === 90;
  const name = (day: string) => (weekly ? t('s.an.weekOf', { day: dayMonth(day) }) : dayMonth(day));
  const total = metricOf(data.current, metric);
  const note = change(total, metricOf(data.previous, metric));
  const say = (value: number) => (metric === 'orders' ? count(value) : money(value));
  const title = t('s.an.last', { what: t(`s.an.${metric}`), n: days });
  return (
    <Panel className="sl-an__chart" testId="analytics-chart">
      <div className="sl-an__head">
        <h2>{title}</h2>
        <p className="sf-narrow">
          <b>{say(total)}</b>
          <small data-tone={metric === 'commission' ? 'plain' : note.tone}>{note.text}</small>
        </p>
        <Switch label={t('s.an.view')} value={view} onChange={setView} options={VIEWS.map((one) => ({ value: one, label: t(one === 'bars' ? (weekly ? 's.an.weekly' : 's.an.daily') : `s.an.${one}`) }))} testId="analytics-view" />
      </div>
      {view === 'table' ? (
        <div className="sl-an__table" tabIndex={0} role="region" aria-label={title}>
          <table className="sl-table">
            <thead>
              <tr>
                <th scope="col">{t('s.an.date')}</th>
                {METRICS.map((one) => (
                  <th key={one} scope="col">
                    {t(`s.an.${one}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {stepsOf(data.daily, days)
                .reverse()
                .map((day) => (
                  <tr key={day.day}>
                    <th scope="row">{name(day.day)}</th>
                    <td>{money(day.sales_paisa)}</td>
                    <td>{count(day.orders)}</td>
                    <td>{money(day.commission_paisa)}</td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      ) : (
        <>
          {view === 'total' ? (
            <p className="sl-an__keys">
              <span data-key="now">{t('s.an.now')}</span>
              <span data-key="before">{t('s.an.before')}</span>
            </p>
          ) : null}
          <SellerChart points={pointsOf(data, metric, view, { name, short: dayShort })} view={view === 'bars' ? 'bars' : 'line'} unit={metric === 'orders' ? 'count' : 'money'} label={title} beforeLabel={t('s.an.before')} height={260} testId="analytics-figure" />
        </>
      )}
    </Panel>
  );
}

/** From the opened link to the delivered parcel; each bar against the widest. */
function Funnel({ data }: { data: DailyReport }) {
  const { t, num, count, dayMonth } = useSums();
  const { rate } = useRates();
  const f = data.funnel;
  const now = data.current;
  const most = Math.max(f.people, f.orders);
  const of100 = f.orders_of_people_bps === null ? null : Math.round(f.orders_of_people_bps / 100);
  const left = f.bots + f.previews;
  const steps = [
    { key: 'people', value: f.people, note: left ? t('s.an.bots', { n: left }) : t('s.an.noBots') },
    { key: 'made', value: f.orders, note: of100 === null || of100 > 100 ? t('s.an.codes') : of100 < 1 ? t('s.an.under1') : t('s.an.of100', { n: num(of100) }) },
    { key: 'delivered', value: f.delivered, note: f.delivery_rate_bps === null ? '' : t('s.an.ofFinished', { pct: rate(f.delivery_rate_bps) }) },
  ] as const;
  const rest = [now.on_way ? t('s.an.onWay', { n: now.on_way }) : null, now.returned ? t('s.an.backN', { n: now.returned }) : null, now.cancelled ? t('s.an.cancelled', { n: now.cancelled }) : null].filter(Boolean);
  return (
    <Panel title={t('s.an.funnel')} testId="analytics-funnel">
      <ol className="sl-steps3">
        {steps.map((step) => (
          <li key={step.key}>
            <span>
              {t(`s.an.${step.key}`)}
              <b>{count(step.value)}</b>
            </span>
            <i data-good={step.key === 'delivered' || undefined}>
              <i style={{ width: `${share(step.value, most)}%` }} />
            </i>
            {step.note ? <small>{step.note}</small> : null}
          </li>
        ))}
      </ol>
      {rest.length ? <p className="sl-an__rest">{rest.join(', ')}</p> : null}
      {f.clicks_since ? <p className="sf-soft">{t('s.an.since', { day: dayMonth(f.clicks_since) })}</p> : null}
    </Panel>
  );
}

/** At most three lines the orders really say, each with one thing to do. */
function Cards({ data, days, onCreator }: { data: DailyReport; days: Period; onCreator: (id: string) => void }) {
  const { t, num, count } = useSums();
  const cards = cardsOf(data);
  if (!cards.length) return null;
  return (
    <ul className="sl-says" data-testid="analytics-says">
      {cards.map(({ insight, creator }) => {
        const p = insight.params;
        const name = firstName(creator?.name ?? String(p.creator ?? ''));
        const pct = (value: unknown) => num(Number(value ?? 0));
        const chat = creator?.handle ? `/creators/inbox?with=${encodeURIComponent(creator.handle)}` : '/creators/inbox';
        const page = creator?.handle ? creatorHref(creator.handle) : '/creators/explore';
        const card = ((): { title: string; body: string; act: string; href?: string; open?: string } | null => {
          switch (insight.code) {
            case 'TOO_FEW':
              return { title: t('s.an.few', { n: Number(p.orders ?? 0) }), body: t('s.an.fewBody'), act: t(days === 90 ? 's.an.find' : 's.an.see90'), href: days === 90 ? '/creators/explore' : '/analytics?days=90' };
            case 'TOP_SHARE':
              return { title: t('s.an.top', { name }), body: t('s.an.topBody', { pct: pct(p.share_pct), count: count(creator?.delivered ?? 0), n: creator?.delivered ?? 0 }), act: t('s.an.topDo', { name }), href: page };
            case 'CREATOR_CHECK': {
              if (!creator) return null;
              const rest = others(data.creators, creator);
              return {
                title: t('s.an.check', { name, back: count(creator.returned), n: creator.finished }),
                body: `${rest.finished ? t('s.an.checkRest', { back: count(rest.back), all: count(rest.finished) }) : ''} ${t('s.an.checkBody')}`.trim(),
                act: t('s.an.message', { name }),
                href: chat,
              };
            }
            case 'CREATOR_QUIET':
              return { title: t('s.an.quiet', { name, n: Number(p.days ?? 0) }), body: t('s.an.quietBody'), act: t('s.an.message', { name }), href: chat };
            case 'RISING':
              return { title: t('s.an.rising', { name, pct: pct(p.pct) }), body: t('s.an.risingBody'), act: t('s.an.topDo', { name }), href: page };
            case 'CODE_VS_LINK':
              return { title: t(p.better === 'CODE' ? 's.an.code' : 's.an.link'), body: t('s.an.codeBody', { code: pct(p.code_rate_pct), link: pct(p.link_rate_pct) }), act: t('s.an.tell'), href: '/creators/inbox' };
            case 'DISTRICT_RETURNS':
              return { title: t('s.an.district', { place: String(p.district ?? ''), pct: pct(p.rate_pct) }), body: t('s.an.districtBody', { pct: pct(p.average_pct) }), act: t('s.an.orders'), href: '/creators/orders?status=returned' };
            default:
              return null;
          }
        })();
        if (!card) return null;
        return (
          <li key={insight.code}>
            {creator ? (
              <button type="button" className="sl-says__face" onClick={() => onCreator(creator.creator_tenant_id)} aria-label={t('s.an.open', { name: creator.name })}>
                <Face name={creator.name} url={creator.avatar_url} size={46} />
              </button>
            ) : null}
            <span>
              <b>{card.title}</b>
              <small>{card.body}</small>
              {card.href ? (
                <Link className="sf-link" href={card.href}>
                  {card.act}
                </Link>
              ) : null}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

const COLUMNS = ['clicks', 'orders', 'delivered', 'delivery_rate_bps', 'sales_paisa', 'commission_paisa', 'back_per_taka_x100'] as const;
type Column = (typeof COLUMNS)[number];
const SORTABLE = new Set<string>(SORT_KEYS);

function Creators({ rows, onFile, onPick }: { rows: CreatorRow[]; onFile: () => void; onPick: (id: string) => void }) {
  const { t, money, count } = useSums();
  const { rate, back } = useRates();
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: 'sales_paisa', desc: true });
  const cell = (row: CreatorRow, key: Column) => (key === 'sales_paisa' || key === 'commission_paisa' ? money(row[key]) : key === 'delivery_rate_bps' ? rate(row[key]) : key === 'back_per_taka_x100' ? back(row[key]) : count(row[key]));
  const shown = sortCreators(rows, sort.key, sort.desc);
  return (
    <Panel
      title={t('s.an.creators')}
      className="sl-an__creators"
      testId="analytics-creators"
      aside={
        <button type="button" className="sf-btn" onClick={onFile} data-testid="analytics-csv">
          {t('s.an.csv')}
        </button>
      }
    >
      {rows.length ? (
        <table className="sl-table">
          <thead>
            <tr>
              <th scope="col">{t('s.an.creator')}</th>
              {COLUMNS.map((key) =>
                SORTABLE.has(key) ? (
                  <th key={key} scope="col" aria-sort={sort.key === key ? (sort.desc ? 'descending' : 'ascending') : undefined}>
                    <button type="button" onClick={() => setSort({ key: key as SortKey, desc: sort.key === key ? !sort.desc : true })}>
                      {t(`s.an.col.${key}`)}
                    </button>
                  </th>
                ) : (
                  <th key={key} scope="col">
                    {t(`s.an.col.${key}`)}
                  </th>
                ),
              )}
              <th scope="col">
                <span className="sf-hidden">{t('s.an.verdict')}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {shown.map((row) => (
              <tr key={row.creator_tenant_id} data-chip={row.chip}>
                <th scope="row">
                  <button type="button" className="sl-open" onClick={() => onPick(row.creator_tenant_id)}>
                    <Face name={row.name} url={row.avatar_url} size={42} />
                    <span>
                      <b>{row.name}</b>
                      <small className="sf-wide">{t(`an.pf.${row.platform}` as 'an.pf.OTHER')}</small>
                      <small className="sf-narrow">{t('s.an.line', { count: count(row.delivered), pct: rate(row.delivery_rate_bps) })}</small>
                    </span>
                  </button>
                </th>
                {COLUMNS.map((key) => (
                  <td key={key} data-col={key}>
                    {cell(row, key)}
                    {key === 'sales_paisa' ? <small className="sf-narrow">{t('s.an.lineFee', { sum: money(row.commission_paisa) })}</small> : null}
                  </td>
                ))}
                <td data-col="chip">
                  <Pill tone={CHIP_TONE[row.chip]}>{t(`s.an.q.${row.chip}`)}</Pill>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <Nothing title={t('s.an.noOrders')} />
      )}
    </Panel>
  );
}

function Bars({ rows, name }: { rows: SplitRow[]; name: (key: string) => string }) {
  const { t, count } = useSums();
  const { rate } = useRates();
  const most = Math.max(0, ...rows.map((row) => row.orders));
  return (
    <ul className="sl-split">
      {rows.map((row) => (
        <li key={row.key}>
          <span>{name(row.key)}</span>
          <i>
            <i style={{ width: `${share(row.orders, most)}%` }} />
          </i>
          <b>{count(row.orders)}</b>
          <small>{row.delivery_rate_bps === null ? '' : t('s.an.arrive', { pct: rate(row.delivery_rate_bps) })}</small>
        </li>
      ))}
    </ul>
  );
}

function Where({ rows, note }: { rows: SplitRow[]; note: { district: string; rate_pct: number } | null }) {
  const { t, num } = useSums();
  return (
    <Panel title={t('s.an.where')} testId="analytics-where">
      {rows.length ? <Bars rows={rows} name={(key) => (key === 'OTHERS' ? t('s.an.elsewhere') : key)} /> : <p className="sf-soft">{t('s.an.noOrders')}</p>}
      {note ? <p className="sf-soft">{t('s.an.advance', { place: note.district, pct: num(note.rate_pct) })}</p> : null}
    </Panel>
  );
}

/** The week by time of day. The colour repeats what the best time says in words. */
function When({ cells, best }: { cells: number[][]; best: { weekday: number; slot: number } | null }) {
  const { t, num } = useSums();
  const most = Math.max(0, ...cells.flat());
  const busiest = busiestCell(cells);
  const slot = best ? SLOTS[best.slot]! : null;
  const line = best && slot ? t('s.an.best', { day: t(`s.an.on.${WEEKDAYS[best.weekday]!}`), time: t(`s.an.at.${slot}`), hour: num(SLOT_START[slot] % 12 || 12) }) : t('s.an.bestLater');
  return (
    <Panel title={t('s.an.when')} className="sl-an__when" testId="analytics-when">
      <p className={best ? undefined : 'sf-soft'}>{line}</p>
      {busiest ? (
        <table className="sl-heat">
          <thead>
            <tr>
              <td />
              {SLOTS.map((one) => (
                <th key={one} scope="col">
                  {t(`s.an.slot.${one}`)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {WEEKDAYS.map((day, d) => (
              <tr key={day}>
                <th scope="row">{t(`s.an.wd.${day}`)}</th>
                {SLOTS.map((one, s) => {
                  const orders = cells[s]?.[d] ?? 0;
                  return (
                    <td key={one} data-heat={heat(orders, most)} title={t('s.an.cell', { n: orders })}>
                      <span className="sf-hidden">{num(orders)}</span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </Panel>
  );
}

/** What stands under the first look: each product, where the orders came from, what creators say. */
function More({ data }: { data: DailyReport }) {
  const { t, locale, money, num, count } = useSums();
  const { rate, back } = useRates();
  const title = useTitle();
  const { platform, method } = data.splits;
  const f = data.feedback;
  const reply = f.reply_median_minutes;
  const said = [
    f.rating ? t('s.an.rated', { rating: num(Number(f.rating.rating_avg ?? f.rating.rating).toFixed(1)), n: f.rating.reviews }) : null,
    f.statements ? t('s.an.onTime', { on: count(f.statements.on_time), all: count(f.statements.total) }) : null,
    reply == null ? null : t('s.an.reply', { time: reply < 120 ? t('s.an.minutes', { n: Math.round(reply) }) : t('s.an.hours', { n: Math.round(reply / 60) }) }),
    f.disputes ? t('s.an.disputes', { n: f.disputes.total, solved: count(f.disputes.solved) }) : null,
  ].filter((line): line is string => Boolean(line));
  const recent = f.recent ?? [];
  if (!data.listings.length && !platform.length && !method.length && !said.length && !recent.length) return null;
  return (
    <details className="sf-card sf-more" data-testid="analytics-more">
      <summary>{t('s.an.more')}</summary>
      {data.listings.length ? (
        <div className="sl-an__table" tabIndex={0} role="region" aria-label={t('s.an.products')}>
          <table className="sl-table">
            <thead>
              <tr>
                <th scope="col">{t('s.an.products')}</th>
                <th scope="col">{t('s.an.creators')}</th>
                {(['orders', 'delivery_rate_bps', 'sales_paisa', 'commission_paisa', 'back_per_taka_x100'] as const).map((key) => (
                  <th key={key} scope="col">
                    {t(`s.an.col.${key}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.listings.map((row) => (
                <tr key={row.listing_id}>
                  <th scope="row">
                    <Link href={`/creators/deals/${row.listing_id}`}>{title({ title_en: row.title, title_bn: row.title_bn })}</Link>
                  </th>
                  <td>{count(row.creators)}</td>
                  <td>{count(row.orders)}</td>
                  <td>{rate(row.delivery_rate_bps)}</td>
                  <td>{money(row.sales_paisa)}</td>
                  <td>{money(row.commission_paisa)}</td>
                  <td>{back(row.back_per_taka_x100)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <div className="sl-an__two">
        {platform.length ? (
          <section>
            <h3>{t('s.an.apps')}</h3>
            <Bars rows={platform} name={(key) => t(`an.pf.${key}` as 'an.pf.OTHER')} />
          </section>
        ) : null}
        {method.length ? (
          <section>
            <h3>{t('s.an.how')}</h3>
            <Bars rows={method} name={(key) => t(`s.an.m.${key}` as SellerKey)} />
          </section>
        ) : null}
      </div>
      {said.length || recent.length ? (
        <section>
          <h3>{t('s.an.say')}</h3>
          <ul className="sl-an__said" lang={locale}>
            {said.map((line) => (
              <li key={line}>{line}</li>
            ))}
            {recent.map((one) => (
              <li key={one.submitted_at}>
                “{one.text}” <small>{t('s.an.stars', { n: one.stars })}</small>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </details>
  );
}

/** One creator: orders per day with their posts marked, and where to go from here. */
function CreatorPanelView({ id, row, days, back, onClose }: { id: string; row: CreatorRow | null; days: Period; back: string; onClose: () => void }) {
  const { t, money, num, day: dayShort, dayMonth, count } = useSums();
  const { rate } = useRates();
  const panel = useApi<CreatorPanel>(`/market/seller/analytics/creators/${encodeURIComponent(id)}`, { days });
  const data = panel.data;
  const posts = data ? data.daily.filter((day) => day.posted) : [];
  const name = row?.name ?? t('s.an.creator');
  const how = (key: string) => t(`s.an.m.${key}` as SellerKey);
  return (
    <SidePanel
      title={name}
      back={back}
      onClose={onClose}
      foot={
        row?.handle ? (
          <>
            <Link className="sf-btn sf-btn--main" href={`/creators/inbox?with=${encodeURIComponent(row.handle)}`}>
              {t('s.an.message', { name: firstName(name) })}
            </Link>
            <Link className="sf-btn" href={creatorHref(row.handle)}>
              {t('s.msg.page')}
            </Link>
          </>
        ) : null
      }
    >
      <div className="sl-anpanel" data-testid="creator-panel">
        {panel.error && !data ? <ErrorState error={panel.error} onRetry={panel.reload} /> : null}
        {!data && !panel.error ? <Holding height={320} /> : null}
        {data ? (
          <>
            <dl className="sf-sums">
              <div>
                <dt>{t('s.an.sales')}</dt>
                <dd>{money(data.totals.sales_paisa)}</dd>
              </div>
              <div>
                <dt>{t('s.an.orders')}</dt>
                <dd>{t('s.an.line', { count: count(data.totals.delivered), pct: rate(data.totals.delivery_rate_bps) })}</dd>
              </div>
              <div>
                <dt>{t('s.an.commission')}</dt>
                <dd>{money(data.totals.commission_paisa)}</dd>
              </div>
            </dl>
            <h3>{t('s.an.perDay')}</h3>
            <SellerChart points={data.daily.map((day) => ({ key: day.day, name: day.posted ? `${dayMonth(day.day)}, ${t('s.an.posted')}` : dayMonth(day.day), short: dayShort(day.day), value: day.orders }))} view="bars" unit="count" label={t('s.an.perDay')} testId="creator-chart" />
            <p className="sf-soft">{posts.length ? t('s.an.posts', { days: posts.map((day) => dayMonth(day.day)).join(', ') }) : t('s.an.noPosts')}</p>
            {data.story ? <p>{t('s.an.story', { app: t(`an.pf.${data.story.params.platform}` as 'an.pf.OTHER'), day: dayMonth(data.story.params.date), n: data.story.params.orders, days: data.story.params.days })}</p> : null}
            {data.districts.length ? <p>{t('s.an.theirBuyers', { places: data.districts.map((one) => one.key).join(', ') })}</p> : null}
            {data.methods.length ? <p>{t('s.an.theirWay', { ways: data.methods.map((one) => `${how(one.key)} ${count(one.orders)}`).join(', ') })}</p> : null}
            {data.your_rating ? <p>{t('s.an.yourStars', { n: num(data.your_rating.stars) })}</p> : null}
            {row?.handle ? (
              <Link className="sf-link" href={`/creators/orders?range=all&creator=${encodeURIComponent(row.handle)}`}>
                {t('s.an.theirOrders')}
              </Link>
            ) : null}
          </>
        ) : null}
      </div>
    </SidePanel>
  );
}

/** Before the first creator order: what this page will say, and the next step to it. */
function FirstOrder({ hasProduct, known }: { hasProduct: boolean; known: boolean }) {
  const { t } = useSums();
  if (!known) return <Holding height={220} />;
  return (
    <section className="sf-card" data-testid="analytics-empty">
      <Nothing title={t('s.an.first')} hint={t('s.an.firstBody')}>
        <Link className="sf-btn sf-btn--main" href={hasProduct ? '/creators/explore' : '/creators/deals/new'} data-testid="analytics-empty-cta">
          {t(hasProduct ? 's.an.find' : 's.an.post')}
        </Link>
      </Nothing>
    </section>
  );
}
