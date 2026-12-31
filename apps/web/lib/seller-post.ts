/** Posting a product on one page (seller app final, D14 and D15), apart from React. */
import type { ListingDraft } from './listings.ts';

/** What is wrong on the form, for the wrong field's `aria-describedby`. */
export const PROBLEM_ID = 'listing-problem';

/** `GET /market/usual-commission`: null while a category has too few products to say. */
export interface UsualRate {
  category: string;
  products: number | null;
  low_bps: number | null;
  high_bps: number | null;
}

export function rateAdvice(ratePct: number, usual: UsualRate | null): { tone: 'low' | 'good' | 'high'; low: number; high: number } | null {
  if (usual?.low_bps == null || usual.high_bps == null) return null;
  const low = usual.low_bps / 100;
  const high = usual.high_bps / 100;
  return { tone: ratePct < low ? 'low' : ratePct > high ? 'high' : 'good', low, high };
}

/** The API keeps up to three key points of this many letters each. */
export const POINT_LENGTH = 200;

/** One text box is three points for the API: by line, and a long line goes on in the next one. */
export function sayPoints(text: string): ListingDraft['points'] {
  const points: string[] = [];
  for (const line of text.split('\n').map((one) => one.trim()).filter(Boolean)) {
    let rest = line;
    while (rest) {
      const space = rest.length > POINT_LENGTH ? rest.lastIndexOf(' ', POINT_LENGTH) : -1;
      const end = rest.length <= POINT_LENGTH ? rest.length : space > 0 ? space : POINT_LENGTH;
      points.push(rest.slice(0, end).trim());
      rest = rest.slice(end).trim();
    }
  }
  // More lines than points: the last one takes the rest, as far as it fits.
  if (points.length > 3) points.splice(2, points.length, points.slice(2).join(' ').slice(0, POINT_LENGTH));
  return [points[0] ?? '', points[1] ?? '', points[2] ?? ''];
}

export const sayText = (points: ListingDraft['points']): string => points.filter(Boolean).join('\n');
