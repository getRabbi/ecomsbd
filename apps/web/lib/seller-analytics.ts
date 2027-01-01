import { SLOTS, type AnalyticsReport, type CreatorRow, type Insight, type Period } from './analytics.ts';
import { soFar, type ChartPoint } from './seller-chart.ts';

/** Analytics of the seller (Analytics.dc.html): one metric at a time, per day or as a running total. */
export const METRICS = ['sales', 'orders', 'commission'] as const;
export type Metric = (typeof METRICS)[number];
export const VIEWS = ['total', 'bars', 'table'] as const;
export type View = (typeof VIEWS)[number];

export interface Day {
  day: string;
  sales_paisa: number;
  orders: number;
  commission_paisa: number;
}
export type DailyReport = AnalyticsReport & { daily: Day[]; daily_before: Day[] };

const FIELD = { sales: 'sales_paisa', orders: 'orders', commission: 'commission_paisa' } as const;

export const metricOf = (day: Omit<Day, 'day'>, metric: Metric): number => day[FIELD[metric]];

/** A week each at 90 days, from the period's first day; the last one may be short. */
export function weeks(rows: readonly Day[]): Day[] {
  const out: Day[] = [];
  rows.forEach((row, i) => {
    const week = out.at(-1);
    if (i % 7 === 0 || !week) out.push({ ...row });
    else {
      week.sales_paisa += row.sales_paisa;
      week.orders += row.orders;
      week.commission_paisa += row.commission_paisa;
    }
  });
  return out;
}

export const stepsOf = (rows: readonly Day[], days: Period): Day[] => (days === 90 ? weeks(rows) : [...rows]);

/** The points of the chart. The period before is beside a running total only (a bar has one value). */
export function pointsOf(report: Pick<DailyReport, 'daily' | 'daily_before' | 'days'>, metric: Metric, view: View, words: { name: (day: string) => string; short: (day: string) => string }): ChartPoint[] {
  const now = stepsOf(report.daily, report.days);
  const values = now.map((day) => metricOf(day, metric));
  const total = view === 'total';
  const shown = total ? soFar(values) : values;
  const before = total ? soFar(stepsOf(report.daily_before, report.days).map((day) => metricOf(day, metric))) : [];
  return now.map((day, i) => ({ key: day.day, name: words.name(day.day), short: words.short(day.day), value: shown[i]!, ...(before[i] === undefined ? {} : { before: before[i] }) }));
}

/** How a sum moved against the period before: whole per cent, or null when there was nothing. */
export function moved(now: number, before: number): number | null {
  return before > 0 ? Math.round(((now - before) * 100) / before) : null;
}

/** The share of the widest bar, at least a sliver when there is something. */
export const share = (value: number, most: number): number => (value > 0 && most > 0 ? Math.max(2, Math.round((value * 100) / most)) : 0);

/** 0 = nothing, 1 to 5 = how full a cell of the week is against its fullest. */
export function heat(value: number, most: number): number {
  return value > 0 && most > 0 ? Math.max(1, Math.ceil((value * 5) / most)) : 0;
}

/** The hour before which a post helps, by slot of the day. */
export const SLOT_START: Record<(typeof SLOTS)[number], number> = { morning: 6, midday: 12, afternoon: 16, evening: 20, night: 0 };

/** The lines worth a card. The best time stands beside the week itself. */
export function cardsOf(report: Pick<AnalyticsReport, 'insights' | 'creators'>): { insight: Insight; creator: CreatorRow | null }[] {
  return report.insights
    .filter((insight) => insight.code !== 'BEST_TIME')
    .map((insight) => ({
      insight,
      creator: report.creators.find((row) => (insight.action.creator_tenant_id ? row.creator_tenant_id === insight.action.creator_tenant_id : row.name !== '' && row.name === insight.params.creator)) ?? null,
    }));
}

/** What came back of the other creators' finished parcels, to compare one with. */
export function others(rows: readonly CreatorRow[], creator: CreatorRow): { back: number; finished: number } {
  return rows.reduce((sum, row) => (row === creator ? sum : { back: sum.back + row.returned, finished: sum.finished + row.finished }), { back: 0, finished: 0 });
}
