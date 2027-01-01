import { scaleOf } from './earnings-chart.ts';

/** The seller's charts (docs/design/seller-final): one metric at a time in the brand's colour,
 *  the period before as a dashed grey line. The drawing maths is the Studio's (`earnings-chart`). */

export type ChartUnit = 'money' | 'count';

export interface ChartPoint {
  key: string;
  /** Its date in words, and the short one under the chart. */
  name: string;
  short: string;
  value: number;
  /** The same moment one period earlier. */
  before?: number;
  /** Drawn lighter: outside the month or week the numbers above speak of. */
  soft?: boolean;
}

/** Whole steps of 1, 2 or 5 × 10ⁿ, at most four above zero. */
export function countScale(most: number): { top: number; ticks: number[] } {
  const max = Math.max(0, Math.ceil(most));
  for (let power = 1; ; power *= 10) {
    for (const base of [1, 2, 5]) {
      const step = base * power;
      const n = Math.max(1, Math.ceil(max / step));
      if (n <= 4) return { top: n * step, ticks: Array.from({ length: n + 1 }, (_, i) => i * step) };
    }
  }
}

export const scaleFor = (most: number, unit: ChartUnit): { top: number; ticks: number[] } => (unit === 'money' ? scaleOf(most) : countScale(most));

/** The sum so far at each point. */
export function soFar(values: readonly number[]): number[] {
  let sum = 0;
  return values.map((value) => (sum += value));
}
