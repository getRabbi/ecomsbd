/**
 * The Earnings chart's arithmetic, apart from React so that it can be tested: the running
 * total, a readable scale, where bars and points stand, and which dates get a label.
 * Sums come from the API; the only additions here are points of the same answer.
 */

export type EarnRange = '7' | '30' | '90' | 'all';
export const RANGES: EarnRange[] = ['7', '30', '90', 'all'];

export interface EarnPoint {
  /** Dhaka days, both in: the same day for a daily point. */
  date: string;
  until: string;
  campaign_paisa: number;
  commission_paisa: number;
  orders: number;
}

export interface EarnTotals {
  campaign_paisa: number;
  commission_paisa: number;
  total_paisa: number;
  orders: number;
}

export interface EarningsSeries {
  range: EarnRange;
  bucket: 'day' | 'week' | 'month';
  from: string | null;
  to: string;
  points: EarnPoint[];
  totals: EarnTotals;
  previous: { from: string; to: string; points: EarnPoint[]; totals: EarnTotals } | null;
  top_links: {
    contract_id: string;
    listing_id: string;
    delivered: number;
    earned_paisa: number;
    title_en: string | null;
    title_bn: string | null;
    image_url: string | null;
  }[];
}

export const rangeParam = (raw: string | null): EarnRange => (RANGES.includes(raw as EarnRange) ? (raw as EarnRange) : '30');

export const sumOf = (point: Pick<EarnPoint, 'campaign_paisa' | 'commission_paisa'>): number => point.campaign_paisa + point.commission_paisa;

/** The total so far at each point. */
export function running(points: Pick<EarnPoint, 'campaign_paisa' | 'commission_paisa'>[]): number[] {
  let sum = 0;
  return points.map((point) => (sum += sumOf(point)));
}

/** Round steps of 1, 2, 2.5 or 5 × 10ⁿ taka, at most four of them above zero; in paisa. */
export function scaleOf(maxPaisa: number): { top: number; ticks: number[] } {
  const max = Math.max(0, maxPaisa) / 100;
  if (max === 0) return { top: 100_000, ticks: [0, 50_000, 100_000] };
  for (let power = 10; ; power *= 10) {
    for (const base of [1, 2, 2.5, 5]) {
      const step = base * power;
      const n = Math.ceil(max / step - 1e-9);
      if (n <= 4) return { top: Math.max(1, n) * step * 100, ticks: Array.from({ length: Math.max(1, n) + 1 }, (_, i) => i * step * 100) };
    }
  }
}

/** 2500 → "2,500"; from ten thousand in K, from a lakh in L. The words around it are the caller's. */
export function axisNumber(paisa: number): { n: string; unit: '' | 'k' | 'l' } {
  const taka = Math.round(paisa / 100);
  const short = (value: number) => String(Math.round(value * 100) / 100);
  if (taka >= 100_000) return { n: short(taka / 100_000), unit: 'l' };
  if (taka >= 10_000) return { n: short(taka / 1_000), unit: 'k' };
  return { n: taka.toLocaleString('en-US'), unit: '' };
}

export interface Box {
  left: number;
  right: number;
  top: number;
  bottom: number;
}

export const yOf = (paisa: number, top: number, box: Box): number =>
  box.bottom - (Math.min(Math.max(0, paisa), top) / top) * (box.bottom - box.top);

/** Where point `i` of `n` stands: a line runs edge to edge, one point alone is in the middle. */
export function lineX(i: number, n: number, box: Box): number {
  return n <= 1 ? (box.left + box.right) / 2 : box.left + (i / (n - 1)) * (box.right - box.left);
}

export const slotOf = (n: number, box: Box): number => (box.right - box.left) / Math.max(1, n);
export const barX = (i: number, n: number, box: Box): number => box.left + slotOf(n, box) * (i + 0.5);
export const barWidth = (n: number, box: Box): number => Math.max(2, Math.min(24, slotOf(n, box) * 0.62));

export const linePath = (xy: [number, number][]): string => xy.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`).join('');

/** The two parts of one bar, from the bottom up, 2 px apart. A part without money is not drawn. */
export function barParts(point: EarnPoint, top: number, box: Box): { kind: 'campaign' | 'commission'; y: number; height: number }[] {
  const parts: { kind: 'campaign' | 'commission'; y: number; height: number }[] = [];
  let bottom = box.bottom;
  for (const kind of ['campaign', 'commission'] as const) {
    const paisa = kind === 'campaign' ? point.campaign_paisa : point.commission_paisa;
    if (paisa <= 0) continue;
    // A small sum beside a large one is still seen.
    const height = Math.max(2, box.bottom - yOf(paisa, top, box));
    if (parts.length) bottom -= 2;
    parts.push({ kind, y: Math.max(box.top, bottom - height), height });
    bottom -= height;
  }
  return parts;
}

/** The point nearest to a place on the chart. */
export function nearest(x: number, n: number, box: Box, view: 'line' | 'bars'): number {
  if (n <= 1) return 0;
  const share = (x - box.left) / (box.right - box.left);
  const at = view === 'line' ? Math.round(share * (n - 1)) : Math.floor(share * n);
  return Math.min(n - 1, Math.max(0, at));
}

/** Which points get a date: the first and the last, and at most `most` in all, evenly apart. */
export function labelled(n: number, most: number): number[] {
  if (n <= 0) return [];
  if (n <= most) return Array.from({ length: n }, (_, i) => i);
  const gaps = Math.max(1, most - 1);
  return [...new Set(Array.from({ length: gaps + 1 }, (_, i) => Math.round((i * (n - 1)) / gaps)))];
}

/** Percent against the period before; `null` when there is nothing to compare with. */
export function changeOf(series: Pick<EarningsSeries, 'totals' | 'previous'>): number | null {
  const before = series.previous?.totals.total_paisa ?? 0;
  return before > 0 ? Math.round(((series.totals.total_paisa - before) / before) * 100) : null;
}

/** Campaigns and commission as whole percents that make 100; `null` without money. */
export function splitOf(totals: EarnTotals): { campaign: number; commission: number } | null {
  const [a, b] = [Math.max(0, totals.campaign_paisa), Math.max(0, totals.commission_paisa)];
  if (a + b === 0) return null;
  // Neither side disappears while it has money.
  const campaign = a === 0 ? 0 : b === 0 ? 100 : Math.min(99, Math.max(1, Math.round((a / (a + b)) * 100)));
  return { campaign, commission: 100 - campaign };
}

/** "1,240 clicks, 5.1% of them ordered": one decimal under ten; `null` without a base. */
export function shareText(part: number, whole: number | null): string | null {
  if (!whole) return null;
  const share = (part / whole) * 100;
  return `${share < 10 ? Math.round(share * 10) / 10 : Math.round(share)}%`;
}

/** What becomes available next, one line per Dhaka day. */
export function releaseDays(rows: { hold_until: string; amount_paisa: number }[]): { at: string; amount_paisa: number; count: number }[] {
  const days = new Map<string, { at: string; amount_paisa: number; count: number }>();
  for (const row of [...rows].sort((a, b) => Date.parse(a.hold_until) - Date.parse(b.hold_until))) {
    const day = new Date(row.hold_until).toLocaleDateString('en-CA', { timeZone: 'Asia/Dhaka' });
    const seen = days.get(day);
    if (seen) {
      seen.amount_paisa += row.amount_paisa;
      seen.count += 1;
    } else days.set(day, { at: row.hold_until, amount_paisa: row.amount_paisa, count: 1 });
  }
  return [...days.values()];
}
