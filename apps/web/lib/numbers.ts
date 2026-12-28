/**
 * Numbers people type, in Bangla or English digits (QA-01, QA-05, QA-06).
 *
 * Every reader here looks at the whole input. What it cannot read exactly comes
 * back as `null` for the screen to say so: nothing is rounded, cut short or
 * replaced by a default, because these values become quantities and money.
 */

/** "৩.৫" becomes "3.5". Everything that is not a Bangla digit stays as typed. */
export function asciiDigits(text: string): string {
  return text.replace(/[০-৯]/g, (digit) => String('০১২৩৪৫৬৭৮৯'.indexOf(digit)));
}

/** Digits alone, or commas exactly where English (2,200,000) or South Asian (22,00,000) grouping has them. */
const WHOLE = /^(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})$/;

/** A whole number of zero or more, with or without grouping commas; `null` for anything else. */
export function readWhole(text: string): number | null {
  const clean = asciiDigits(text).trim();
  if (!WHOLE.test(clean)) return null;
  const value = Number(clean.replaceAll(',', ''));
  return Number.isSafeInteger(value) ? value : null;
}

/** A whole number from `min` to `max` in plain digits (a quantity, never "1,0"); `null` for anything else. */
export function readCount(text: string, min: number, max: number): number | null {
  const clean = asciiDigits(text).trim();
  if (!/^\d+$/.test(clean)) return null;
  const value = Number(clean);
  return value >= min && value <= max ? value : null;
}

/**
 * "12.5", "১২.৫" or "12,5" as hundredths: 1250. For a percentage that is basis
 * points. At most two decimals, one separator, and exact: the digits are read as
 * digits, never through a float.
 */
export function readHundredths(text: string): number | null {
  const match = /^(\d{1,9})(?:[.,](\d{1,2}))?$/.exec(asciiDigits(text).trim());
  if (!match) return null;
  return Number(match[1]) * 100 + Number((match[2] ?? '').padEnd(2, '0'));
}

/** Hundredths written out exactly, without trailing zeros: 1234 is "12.34", 1250 "12.5", 1000 "10". */
export function writeHundredths(value: number): string {
  const whole = Math.trunc(Math.abs(value) / 100);
  const rest = String(Math.abs(value) % 100).padStart(2, '0').replace(/0+$/, '');
  return `${value < 0 ? '-' : ''}${whole}${rest ? `.${rest}` : ''}`;
}
