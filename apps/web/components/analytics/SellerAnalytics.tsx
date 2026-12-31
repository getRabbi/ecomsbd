'use client';

import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense, useState } from 'react';

import { Tabs } from '@/components/glass/Tabs';
import { PageHeader } from '@/components/shell';
import { Card, Chip, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { download } from '@/lib/api';
import {
  analyticsHref,
  backPerTaka,
  busiestCell,
  CHART_METRICS,
  changeText,
  changeTone,
  csvPath,
  insightHref,
  KPI_KEYS,
  nextEmptyStep,
  pct,
  PERIODS,
  quadrant,
  readPeriod,
  reportPath,
  SLOTS,
  SORT_KEYS,
  sortCreators,
  SPLIT_TABS,
  WEEKDAYS,
  type AnalyticsReport,
  type ChartMetric,
  type CreatorPanel,
  type CreatorRow,
  type Insight,
  type KpiKey,
  type Period,
  type SortKey,
  type SplitTab,
} from '@/lib/analytics';
import { count, dateLine } from '@/lib/channel';
import type { StringKey } from '@/lib/i18n';
import type { ListingView } from '@/lib/market';
import { ratingText } from '@/lib/market-trust';
import { formatPaisa } from '@/lib/money';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

import { ChartFigure, DailyBars, Heatmap, Quadrant, Sparkline, StackedBars } from './Charts';

type Loc = 'en' | 'bn';

export function SellerAnalytics() {
  return (
    <Suspense fallback={null}>
      <Analytics />
    </Suspense>
  );
}

function Analytics() {
  const { t } = useSession();
  const params = useSearchParams();
  const router = useRouter();
  const days = readPeriod(params.get('days'));
  const listing = params.get('listing');
  const [creator, setCreator] = useState<string | null>(params.get('creator'));
  const report = useApi<AnalyticsReport>(reportPath(days, listing));
  const listings = useApi<{ items: ListingView[] }>('/market/listings');
  const [csvError, setCsvError] = useState<unknown>(null);
  const go = (d: Period, l: string | null) => router.replace(analyticsHref(d, l), { scroll: false });
  const data = report.data;

  return (
    <>
      <PageHeader
        title={t('an.title')}
        subtitle={t('an.subtitle')}
        actions={
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => {
              setCsvError(null);
              download(csvPath(days, listing), `ecomsbd-analytics-${days}d.csv`).catch(setCsvError);
            }}
          >
            {t('an.csv')}
          </button>
        }
      />
      <div className="content stack analyticspage" data-testid="seller-analytics">
        <div className="toolbar" style={{ flexWrap: 'wrap' }}>
          <Tabs
            label={t('an.periodLabel')}
            value={String(days) as '7' | '30' | '90'}
            onChange={(value) => go(readPeriod(value), listing)}
            options={PERIODS.map((p) => ({ value: String(p) as '7' | '30' | '90', label: t('an.period', { n: p }) }))}
            testId="analytics-period"
          />
          <label className="field" style={{ minWidth: 200 }}>
            <span className="field__label">{t('an.listing')}</span>
            <select className="select" value={listing ?? ''} onChange={(e) => go(days, e.target.value || null)}>
              <option value="">{t('an.allListings')}</option>
              {(listings.data?.items ?? []).map((l) => (
                <option key={l.id} value={l.id}>
                  {l.title_en}
                </option>
              ))}
            </select>
          </label>
        </div>
        {csvError ? <ErrorState error={csvError} /> : null}
        {report.error ? <ErrorState error={report.error} onRetry={report.reload} /> : null}
        {!data && !report.error ? <LoadingBlock rows={4} columns={3} /> : null}
        {data?.empty ? <EmptyAnalytics hasListing={(listings.data?.items ?? []).length > 0} /> : null}
        {data && !data.empty ? (
          <Report data={data} days={days} creator={creator} onCreator={setCreator} />
        ) : null}
      </div>
    </>
  );
}

function Report({
  data,
  days,
  creator,
  onCreator,
}: {
  data: AnalyticsReport;
  days: Period;
  creator: string | null;
  onCreator: (id: string | null) => void;
}) {
  const { t, locale } = useSession();
  const loc = locale as Loc;
  return (
    <>
      <ShortAnswer data={data} days={days} />
      <section className="kpigrid" aria-label={t('an.vsPrev', { n: days })}>
        {KPI_KEYS.map((key) => (
          <Kpi key={key} k={key} data={data} />
        ))}
      </section>
      <MainChart data={data} />
      <Funnel data={data} />
      <CreatorsTable rows={data.creators} onPick={onCreator} />
      {creator ? <Panel id={creator} days={days} onClose={() => onCreator(null)} name={data.creators.find((c) => c.creator_tenant_id === creator)?.name ?? ''} /> : null}
      <QuadrantCard data={data} onPick={onCreator} />
      <Where data={data} />
      <When data={data} />
      <ListingsTable data={data} />
      <Feedback data={data} loc={loc} />
    </>
  );
}

// -------------------------------------------------------------- A4 / A5 ---

function insightText(i: Insight, t: (k: StringKey, v?: Record<string, string | number>) => string): string {
  const p: Record<string, string | number> = { ...i.params };
  if (i.code === 'BEST_TIME') {
    p.weekday = t(`an.wd.${WEEKDAYS[Number(p.weekday)] ?? 'sat'}` as StringKey);
    p.slot = t(`an.slot.${SLOTS[Number(p.slot)] ?? 'morning'}` as StringKey);
  }
  if (i.code === 'CODE_VS_LINK') p.better = t(`an.by.${String(p.better)}` as StringKey);
  return t(`an.ins.${i.code}` as StringKey, p);
}

function ShortAnswer({ data, days }: { data: AnalyticsReport; days: Period }) {
  const { t, locale } = useSession();
  const loc = locale as Loc;
  return (
    <section className="card card__body shortanswer" data-testid="short-answer">
      <h2 className="card__title">{t('an.short')}</h2>
      <p className="card__hint">{t('an.periodLine', { from: dateLine(data.first_day, loc), to: dateLine(data.last_day, loc) })}</p>
      <ol style={{ margin: 0, paddingLeft: 20, display: 'grid', gap: 8 }}>
        {data.insights.map((i) => {
          const href = insightHref(i, days);
          const action = t(`an.ins.${i.code}.action` as StringKey, { days: Number(i.action.days ?? 90) });
          return (
            <li key={i.code}>
              {insightText(i, t)}{' '}
              {href ? <Link href={href}>{action} →</Link> : <strong>{action}</strong>}
            </li>
          );
        })}
      </ol>
      <p className="card__hint" style={{ marginTop: 8 }}>
        {t('an.shortHint')}
      </p>
    </section>
  );
}

function kpiValue(key: KpiKey, data: AnalyticsReport, loc: Loc): string {
  const c = data.current;
  switch (key) {
    case 'sales_paisa':
    case 'commission_paisa':
      return formatPaisa(c[key], { locale: loc });
    case 'cost_per_delivered_paisa':
      return c[key] == null ? '—' : formatPaisa(c[key] as number, { locale: loc });
    case 'delivered':
      return count(c.delivered, loc);
    case 'delivery_rate_bps':
      return pct(c.delivery_rate_bps);
    case 'back_per_taka_x100':
      return backPerTaka(c.back_per_taka_x100);
  }
}

function kpiSeries(key: KpiKey, data: AnalyticsReport): number[] {
  return data.series.map((p) => {
    if (key === 'sales_paisa') return p.sales_paisa;
    if (key === 'commission_paisa') return p.commission_paisa;
    if (key === 'delivery_rate_bps') return p.delivery_rate_bps ?? 0;
    if (key === 'delivered') return p.delivered;
    if (key === 'back_per_taka_x100') return p.commission_paisa ? (p.sales_paisa * 100) / p.commission_paisa : 0;
    return p.delivered ? p.commission_paisa / p.delivered : 0;
  });
}

function Kpi({ k, data }: { k: KpiKey; data: AnalyticsReport }) {
  const { t, locale } = useSession();
  const loc = locale as Loc;
  const change = data.changes[k];
  const text = changeText(change, loc);
  const tone = changeTone(change);
  const c = data.current;
  return (
    <div className="card card__body kpi" data-testid={`kpi-${k}`}>
      <span className="card__hint">{t(`an.kpi.${k}` as StringKey)}</span>
      <strong className="kpi__value">{kpiValue(k, data, loc)}</strong>
      {text ? <span className={`delta delta--${tone === 'good' ? 'up' : tone === 'bad' ? 'down' : 'none'}`}>{text}</span> : null}
      <Sparkline values={kpiSeries(k, data)} />
      {k === 'delivered' && c.on_way ? <span className="card__hint">{t('an.kpi.onWay', { n: count(c.on_way, loc) })}</span> : null}
      {k === 'delivery_rate_bps' && data.other_orders_rate_bps != null ? (
        <span className="card__hint">{t('an.kpi.other', { pct: pct(data.other_orders_rate_bps) })}</span>
      ) : null}
      {k === 'commission_paisa' && c.commission_paisa ? (
        <span className="card__hint">
          {t('an.kpi.paidDue', { paid: formatPaisa(c.commission_paid_paisa, { locale: loc }), due: formatPaisa(c.commission_due_paisa, { locale: loc }) })}
        </span>
      ) : null}
    </div>
  );
}

// ---------------------------------------------------------------- A6/A7 ---

function MainChart({ data }: { data: AnalyticsReport }) {
  const { t, locale } = useSession();
  const loc = locale as Loc;
  const [metric, setMetric] = useState<ChartMetric>('orders');
  const label = (start: string) => new Intl.DateTimeFormat(loc === 'bn' ? 'bn-BD' : 'en-GB', { day: 'numeric', month: 'short', timeZone: 'Asia/Dhaka' }).format(new Date(start));
  const bars = data.series.map((p) => ({
    label: label(p.start),
    parts:
      metric === 'orders'
        ? [
            { name: 'delivered', value: p.delivered, color: 'var(--good)' },
            { name: 'returned', value: p.returned, color: 'var(--bad)' },
            { name: 'on_way', value: p.on_way, color: 'var(--warn)' },
          ]
        : [{ name: metric, value: metric === 'sales' ? p.sales_paisa : p.commission_paisa, color: 'var(--brand)' }],
  }));
  const fmt = (n: number) => (metric === 'orders' ? count(n, loc) : formatPaisa(n, { locale: loc }));
  const totals = bars.map((b) => b.parts.reduce((s, x) => s + x.value, 0));
  const top = totals.indexOf(Math.max(...totals));
  const summary = totals.some(Boolean)
    ? t('an.chart.summary', { n: bars.length, label: bars[top]?.label ?? '', value: fmt(totals[top] ?? 0) })
    : t('an.chart.none');
  return (
    <Card
      title={t(`an.chart.${metric}` as StringKey)}
      actions={
        <Tabs
          label={t('an.chart.orders')}
          value={metric}
          onChange={setMetric}
          options={CHART_METRICS.map((m) => ({ value: m, label: t(`an.chart.${m}` as StringKey) }))}
          testId="analytics-metric"
        />
      }
    >
      <ChartFigure title={t(`an.chart.${metric}` as StringKey)} summary={summary}>
        <StackedBars bars={bars} format={fmt} />
      </ChartFigure>
      {metric === 'orders' ? (
        <div className="chiprow">
          <Chip label={t('an.chart.delivered')} tone="good" />
          <Chip label={t('an.chart.returned')} tone="bad" />
          <Chip label={t('an.chart.onWay')} tone="warn" />
        </div>
      ) : null}
    </Card>
  );
}

function Funnel({ data }: { data: AnalyticsReport }) {
  const { t, locale } = useSession();
  const loc = locale as Loc;
  const f = data.funnel;
  const steps = [
    { label: t('an.funnel.people'), value: count(f.people, loc), note: '' },
    { label: t('an.funnel.orders'), value: count(f.orders, loc), note: f.orders_of_people_bps != null ? t('an.funnel.ordersNote', { pct: pct(f.orders_of_people_bps) }) : '' },
    { label: t('an.funnel.delivered'), value: count(f.delivered, loc), note: f.delivery_rate_bps != null ? t('an.funnel.deliveredNote', { pct: pct(f.delivery_rate_bps) }) : '' },
    { label: t('an.funnel.returned'), value: count(f.returned, loc), note: t('an.funnel.returnedNote') },
  ];
  return (
    <Card title={t('an.funnel')}>
      <ol className="funnel" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 10, listStyle: 'none', padding: 0, margin: 0 }}>
        {steps.map((s) => (
          <li key={s.label} className="card card__body">
            <span className="card__hint">{s.label}</span>
            <strong className="kpi__value">{s.value}</strong>
            {s.note ? <span className="card__hint">{s.note}</span> : null}
          </li>
        ))}
      </ol>
      {f.bots || f.previews ? <p className="card__hint">{t('an.funnel.bots', { bots: count(f.bots, loc), previews: count(f.previews, loc) })}</p> : null}
      {f.clicks_since ? <p className="card__hint">{t('an.funnel.since', { date: dateLine(f.clicks_since, loc) })}</p> : null}
    </Card>
  );
}

// --------------------------------------------------------------- A8 / A9 ---

function cell(row: CreatorRow, key: SortKey, loc: Loc): string {
  switch (key) {
    case 'sales_paisa':
    case 'commission_paisa':
      return formatPaisa(row[key], { locale: loc });
    case 'click_to_order_bps':
    case 'delivery_rate_bps':
      return pct(row[key]);
    case 'back_per_taka_x100':
      return backPerTaka(row.back_per_taka_x100);
    default:
      return count(Number(row[key] ?? 0), loc);
  }
}

function CreatorsTable({ rows, onPick }: { rows: CreatorRow[]; onPick: (id: string) => void }) {
  const { t, locale } = useSession();
  const loc = locale as Loc;
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: 'sales_paisa', desc: true });
  const sorted = sortCreators(rows, sort.key, sort.desc);
  if (!rows.length) return <Card title={t('an.creators')}><EmptyState title={t('an.noData')} /></Card>;
  const quality = (row: CreatorRow) => (
    <Chip label={t(`an.q.${row.chip}` as StringKey)} tone={row.chip === 'STAR' ? 'good' : row.chip === 'CHECK_RETURNS' ? 'warn' : 'neutral'} />
  );
  return (
    <Card title={t('an.creators')} hint={t('an.creatorsHint')}>
      <div className="tablewrap analytics-table">
        <table className="table">
          <thead>
            <tr>
              <th scope="col">{t('an.col.name')}</th>
              {SORT_KEYS.map((key) => (
                <th key={key} scope="col" aria-sort={sort.key === key ? (sort.desc ? 'descending' : 'ascending') : undefined}>
                  <button type="button" className="linkbtn" onClick={() => setSort({ key, desc: sort.key === key ? !sort.desc : true })}>
                    {t(`an.col.${key}` as StringKey)}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sorted.map((row) => (
              <tr key={row.creator_tenant_id} onClick={() => onPick(row.creator_tenant_id)} style={{ cursor: 'pointer' }}>
                <th scope="row">
                  <button type="button" className="linkbtn" onClick={() => onPick(row.creator_tenant_id)}>
                    {row.name}
                  </button>
                  <span className="table__sub">
                    {t(`an.pf.${row.platform}` as StringKey)}
                    {row.code ? ` · ${t('an.code', { code: row.code })}` : ''}
                  </span>{' '}
                  {quality(row)}
                </th>
                {SORT_KEYS.map((key) => (
                  <td key={key}>{cell(row, key, loc)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="analytics-cards stack">
        {sorted.map((row) => (
          <button key={row.creator_tenant_id} type="button" className="card card__body" style={{ textAlign: 'left' }} onClick={() => onPick(row.creator_tenant_id)}>
            <strong>{row.name}</strong> {quality(row)}
            <span className="card__hint">
              {t('an.col.orders')}: {cell(row, 'orders', loc)} · {t('an.col.delivery_rate_bps')}: {cell(row, 'delivery_rate_bps', loc)} · {t('an.col.sales_paisa')}:{' '}
              {cell(row, 'sales_paisa', loc)}
            </span>
          </button>
        ))}
      </div>
    </Card>
  );
}

function Panel({ id, days, name, onClose }: { id: string; days: Period; name: string; onClose: () => void }) {
  const { t, locale } = useSession();
  const loc = locale as Loc;
  const panel = useApi<CreatorPanel>(`/market/seller/analytics/creators/${encodeURIComponent(id)}`, { days });
  const d = panel.data;
  const posts = d ? d.daily.filter((x) => x.posted).length : 0;
  const orders = d ? d.daily.reduce((s, x) => s + x.orders, 0) : 0;
  return (
    <Card
      title={t('an.panel', { name })}
      actions={
        <button type="button" className="btn btn--ghost btn--sm" onClick={onClose}>
          {t('an.panel.close')}
        </button>
      }
    >
      <div data-testid="creator-panel">
        {panel.error ? <ErrorState error={panel.error} onRetry={panel.reload} /> : null}
        {!d && !panel.error ? <LoadingBlock rows={2} columns={2} /> : null}
        {d ? (
          <>
            <ChartFigure title={t('an.panel', { name })} summary={t('an.panel.summary', { orders: count(orders, loc), posts: count(posts, loc) })}>
              <DailyBars days={d.daily} />
            </ChartFigure>
            <p className="card__hint">
              {t('an.panel.ago')} · {t('an.panel.posted')} · {t('an.panel.today')}
            </p>
            {d.story ? (
              <p>
                <strong>
                  {t('an.panel.story', {
                    platform: t(`an.pf.${d.story.params.platform}` as StringKey),
                    date: dateLine(d.story.params.date, loc),
                    orders: count(d.story.params.orders, loc),
                    days: d.story.params.days,
                  })}
                </strong>
              </p>
            ) : null}
            {d.districts.length ? (
              <p>
                <span className="card__hint">{t('an.panel.districts')}: </span>
                {d.districts.map((x) => x.key).join(', ')}
              </p>
            ) : null}
            {d.methods.length ? (
              <p>
                <span className="card__hint">{t('an.panel.how')}: </span>
                {d.methods.map((m) => `${t(`an.m.${m.key}` as StringKey)} ${count(m.orders, loc)}`).join(' · ')}
              </p>
            ) : null}
            {d.your_rating ? (
              <p>
                <span className="card__hint">{t('an.panel.rating')}: </span>★ {d.your_rating.stars}
              </p>
            ) : null}
            <div className="toolbar">
              <Link className="btn btn--sm" href="/creators/inbox">
                {t('an.panel.message')}
              </Link>
              <Link className="btn btn--sm" href="/creators/explore">
                {t('an.panel.invite')}
              </Link>
              <Link className="btn btn--sm" href={`/creators/orders?creator=${encodeURIComponent(id)}`}>
                {t('an.panel.orders')}
              </Link>
            </div>
          </>
        ) : null}
      </div>
    </Card>
  );
}

function QuadrantCard({ data, onPick }: { data: AnalyticsReport; onPick: (id: string) => void }) {
  const { t } = useSession();
  if (!data.creators.length) return null;
  const counts = { STAR: 0, PROMISING: 0, CHECK_RETURNS: 0, QUIET: 0, TOO_EARLY: 0, STEADY: 0 };
  for (const c of data.creators) counts[quadrant(c, data.median_orders)] += 1;
  return (
    <Card title={t('an.quad')} hint={t('an.quadHint')}>
      <ChartFigure
        title={t('an.quad')}
        summary={t('an.quad.summary', { stars: counts.STAR, promising: counts.PROMISING, check: counts.CHECK_RETURNS, quiet: counts.QUIET, early: counts.TOO_EARLY })}
      >
        <Quadrant
          dots={data.creators.map((c) => ({
            id: c.creator_tenant_id,
            name: c.name,
            orders: c.orders,
            rateBps: c.delivery_rate_bps,
            commission: c.commission_paisa,
            early: c.orders < 5,
          }))}
          median={data.median_orders}
          labels={{
            tl: t('an.quad.PROMISING'),
            tr: t('an.quad.STAR'),
            bl: t('an.quad.QUIET'),
            br: t('an.quad.CHECK_RETURNS'),
            x: `${t('an.col.orders')} →`,
            y: `${t('an.col.delivery_rate_bps')} →`,
          }}
          onPick={onPick}
        />
      </ChartFigure>
      <p className="card__hint">{t('an.quad.early')}</p>
    </Card>
  );
}

// ------------------------------------------------------------ A10 – A13 ---

function Where({ data }: { data: AnalyticsReport }) {
  const { t, locale } = useSession();
  const loc = locale as Loc;
  const [tab, setTab] = useState<SplitTab>('platform');
  const rows = data.splits[tab];
  const total = Math.max(1, rows.reduce((s, r) => s + r.orders, 0));
  const name = (key: string) =>
    tab === 'platform' ? t(`an.pf.${key}` as StringKey) : tab === 'method' ? t(`an.m.${key}` as StringKey) : key === 'OTHERS' ? t('an.d.OTHERS') : key;
  return (
    <Card
      title={t('an.where')}
      actions={<Tabs label={t('an.where')} value={tab} onChange={setTab} options={SPLIT_TABS.map((s) => ({ value: s, label: t(`an.tab.${s}` as StringKey) }))} testId="analytics-where" />}
    >
      <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 8 }}>
        {rows.map((r) => (
          <li key={r.key}>
            <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
              <span>{name(r.key)}</span>
              <span>
                {count(r.orders, loc)}
                {r.delivery_rate_bps != null ? ` · ${pct(r.delivery_rate_bps)}` : ''}
              </span>
            </div>
            <div style={{ background: 'var(--surface-2)', borderRadius: 4, height: 6 }}>
              <div style={{ width: `${(r.orders * 100) / total}%`, background: 'var(--brand)', height: 6, borderRadius: 4 }} />
            </div>
          </li>
        ))}
      </ul>
      {tab === 'district' && data.splits.district_note ? (
        <p className="card__hint">{t('an.splitNote', { district: data.splits.district_note.district, rate_pct: data.splits.district_note.rate_pct })}</p>
      ) : null}
    </Card>
  );
}

function When({ data }: { data: AnalyticsReport }) {
  const { t } = useSession();
  const best = data.heatmap.best;
  const busiest = busiestCell(data.heatmap.cells);
  const line = best
    ? t('an.whenBest', { weekday: t(`an.wd.${WEEKDAYS[best.weekday]}` as StringKey), slot: t(`an.slot.${SLOTS[best.slot]}` as StringKey) })
    : t('an.whenFew');
  return (
    <Card title={t('an.when')}>
      <ChartFigure
        title={t('an.when')}
        summary={busiest && best ? line : t('an.whenFew')}
      >
        <Heatmap cells={data.heatmap.cells} days={WEEKDAYS.map((d) => t(`an.wd.${d}` as StringKey))} slots={SLOTS.map((s) => t(`an.slot.${s}` as StringKey))} />
      </ChartFigure>
    </Card>
  );
}

function ListingsTable({ data }: { data: AnalyticsReport }) {
  const { t, locale } = useSession();
  const loc = locale as Loc;
  if (!data.listings.length) return null;
  return (
    <Card title={t('an.listings')}>
      <div className="tablewrap" tabIndex={0}>
        <table className="table">
          <thead>
            <tr>
              <th scope="col">{t('an.col.listing')}</th>
              <th scope="col">{t('an.col.creators')}</th>
              <th scope="col">{t('an.col.orders')}</th>
              <th scope="col">{t('an.col.delivery_rate_bps')}</th>
              <th scope="col">{t('an.col.sales_paisa')}</th>
              <th scope="col">{t('an.col.commission_paisa')}</th>
              <th scope="col">{t('an.col.back_per_taka_x100')}</th>
            </tr>
          </thead>
          <tbody>
            {data.listings.map((l) => (
              <tr key={l.listing_id}>
                <th scope="row">
                  <Link href={`/creators/deals/${l.listing_id}`}>{(loc === 'bn' && l.title_bn) || l.title}</Link>
                </th>
                <td>{count(l.creators, loc)}</td>
                <td>{count(l.orders, loc)}</td>
                <td>{pct(l.delivery_rate_bps)}</td>
                <td>{formatPaisa(l.sales_paisa, { locale: loc })}</td>
                <td>{formatPaisa(l.commission_paisa, { locale: loc })}</td>
                <td>{backPerTaka(l.back_per_taka_x100)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function Feedback({ data, loc }: { data: AnalyticsReport; loc: Loc }) {
  const { t } = useSession();
  const f = data.feedback;
  const reply = f.reply_median_minutes;
  const lines = [
    f.rating ? t('an.say.rating', { rating: ratingText(f.rating.rating_avg ?? f.rating.rating, loc), n: count(f.rating.reviews, loc) }) : null,
    f.statements ? t('an.say.statements', { on: count(f.statements.on_time, loc), total: count(f.statements.total, loc) }) : null,
    reply != null
      ? t('an.say.reply', { time: reply < 120 ? t('an.say.minutes', { n: count(Math.round(reply), loc) }) : t('an.say.hours', { n: count(Math.round(reply / 60), loc) }) })
      : null,
    f.disputes ? t('an.say.disputes', { total: count(f.disputes.total, loc), solved: count(f.disputes.solved, loc) }) : null,
  ].filter(Boolean) as string[];
  if (!lines.length && !f.recent?.length) return null;
  return (
    <Card title={t('an.say')}>
      <ul style={{ margin: 0, paddingLeft: 18 }}>
        {lines.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
      {(f.recent ?? []).map((r) => (
        <blockquote key={r.submitted_at} style={{ margin: '8px 0' }}>
          “{r.text}” <span className="card__hint">★{r.stars}</span>
        </blockquote>
      ))}
    </Card>
  );
}

// ------------------------------------------------------------------- A14 ---

function EmptyAnalytics({ hasListing }: { hasListing: boolean }) {
  const { t } = useSession();
  const next = nextEmptyStep(hasListing, false);
  const steps: { key: StringKey; href: string }[] = [
    { key: 'an.empty.step0', href: '/creators/deals/new' },
    { key: 'an.empty.step1', href: '/creators/explore' },
    { key: 'an.empty.step2', href: '/creators/work?tab=products' },
  ];
  const outlines: StringKey[] = ['an.kpi.sales_paisa', 'an.kpi.back_per_taka_x100', 'an.creators', 'an.when'];
  return (
    <section className="card card__body" data-testid="analytics-empty">
      <h2 className="card__title">{t('an.empty.title')}</h2>
      <p>{t('an.empty.body')}</p>
      <ol style={{ display: 'grid', gap: 8, paddingLeft: 20 }}>
        {steps.map((s, i) => (
          <li key={s.key} style={{ fontWeight: i === next ? 700 : 400 }}>
            <Chip label={i < next ? t('an.empty.done') : i === next ? t('an.empty.next') : t('an.empty.then')} tone={i < next ? 'good' : i === next ? 'warn' : 'neutral'} />{' '}
            <Link href={s.href}>{t(s.key)}</Link>
          </li>
        ))}
      </ol>
      {/* U7: the button is the next step itself (Post a listing first, then invite). */}
      <Link className="btn btn--primary btn--sm" href={steps[next]?.href ?? '/creators/explore'} data-testid="analytics-empty-cta">
        {next === 0 ? t('an.empty.step0') : t('an.empty.cta')}
      </Link>
      <div className="kpigrid" style={{ marginTop: 16 }} aria-hidden="true">
        {outlines.map((key) => (
          <div key={key} className="card card__body" style={{ border: '1px dashed var(--stroke-strong)', boxShadow: 'none', minHeight: 64 }}>
            <span className="card__hint">{t('an.empty.outline', { what: t(key) })}</span>
          </div>
        ))}
      </div>
    </section>
  );
}
