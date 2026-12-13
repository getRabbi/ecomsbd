import type { EarningsSummary } from './market-deals.ts';

/**
 * Network-first P5: Studio Home's "Money on its way to you", from the earnings
 * buckets the API already sends: on the way (TRACKED/PENDING), on hold (EARNED),
 * due (RELEASABLE/STATEMENTED: `due` + `available`), paid to you (SETTLED).
 */
export type PipelineKey = 'way' | 'hold' | 'due' | 'paid';

export interface PipelineStep {
  key: PipelineKey;
  amount_paisa: number;
  /** For "on hold": days until the next amount is safe from returns. */
  safeInDays: number | null;
}

export function pipeline(earnings: EarningsSummary | null, now: Date): PipelineStep[] {
  const b = earnings?.buckets ?? {};
  const amount = (...keys: (keyof EarningsSummary['buckets'])[]) => keys.reduce((sum, key) => sum + (b[key]?.amount_paisa ?? 0), 0);
  const next = (earnings?.next_releases ?? [])
    .map((row) => new Date(row.hold_until).getTime())
    .filter((time) => Number.isFinite(time) && time > now.getTime())
    .sort((a, c) => a - c)[0];
  const safeInDays = next === undefined ? null : Math.max(1, Math.ceil((next - now.getTime()) / 86_400_000));
  return [
    { key: 'way', amount_paisa: amount('tracked', 'pending'), safeInDays: null },
    { key: 'hold', amount_paisa: amount('on_hold'), safeInDays },
    { key: 'due', amount_paisa: amount('due', 'available'), safeInDays: null },
    { key: 'paid', amount_paisa: amount('paid'), safeInDays: null },
  ];
}
