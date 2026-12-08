/**
 * V6 Phase H5 on the web: predicted views (§4.1), price advice (§4.2), Value Score
 * (§4.3), matching (§4.4) and the suggested team (§4.5). Types mirror
 * `backend/app/discovery/hire/*`; the rules here are pure so the node tests can hold
 * them (and read the backend files they mirror). Predictions rank and advise; they
 * never change an amount (V6 invariant 8).
 */

export interface Quantiles {
  p10: number;
  p25: number;
  median: number;
  p75: number;
  p90: number;
}

/** `view_prediction()` in `backend/app/discovery/hire/service.py`. */
export interface PredictionView extends Quantiles {
  platform: string;
  format: string;
  /** What the platform will count for the content; the quantiles above are the placement's. */
  content: Quantiles;
  exposure: number;
  learned: boolean;
  videos: number;
  tier: string;
}

/** Where P10, P25, the median and P90 sit on a bar from P10 to P90 (per cent). */
export function predictionBar(p: Pick<Quantiles, 'p10' | 'p25' | 'median' | 'p90'>): {
  p25: number;
  median: number;
} {
  const span = p.p90 - p.p10;
  if (span <= 0) return { p25: 50, median: 50 };
  const at = (v: number) => Math.round(((v - p.p10) / span) * 100);
  return { p25: at(p.p25), median: at(p.median) };
}

/** The share of the video's viewers who see the placement, when it is not all of them. */
export function exposurePercent(p: Pick<PredictionView, 'exposure'>): number | null {
  return p.exposure < 1 ? Math.round(p.exposure * 100) : null;
}

export const hireIntelEn = {
  'hire.i.views': 'Predicted views',
  'hire.i.range': '{low}–{high} in 8 of 10 posts',
  'hire.i.basis': 'From {n} verified videos',
  'hire.i.exposure': '{pct}% of the video’s viewers see this placement',
  'hire.i.learned': 'Adjusted with settled hires',
};

export const hireIntelBn: Record<keyof typeof hireIntelEn, string> = {
  'hire.i.views': 'সম্ভাব্য ভিউ',
  'hire.i.range': '১০টার মধ্যে ৮টা পোস্টে {low}–{high}',
  'hire.i.basis': '{n}টা যাচাই করা ভিডিও থেকে',
  'hire.i.exposure': 'ভিডিওর দর্শকদের {pct}% এই জায়গাটা দেখেন',
  'hire.i.learned': 'শেষ হওয়া হায়ার দিয়ে ঠিক করা',
};
