/**
 * Bangla headings and sublines must not end on a single word ("রাখে।" alone
 * on the last line). CSS does most of it (`text-wrap: balance` on headings,
 * `pretty` on sublines); this is the fallback for browsers without them: a
 * non-breaking space before the last word keeps the last two words together.
 * English text and strings of one or two words are returned unchanged.
 */

const NBSP = String.fromCharCode(0xa0);

function isBangla(text: string): boolean {
  for (let i = 0; i < text.length; i += 1) {
    const c = text.charCodeAt(i);
    if (c >= 0x980 && c <= 0x9ff) return true;
  }
  return false;
}

export function keepLastWords(text: string): string {
  if (!isBangla(text)) return text;
  const trimmed = text.trimEnd();
  const last = trimmed.lastIndexOf(' ');
  // Two spaces at least, so the line can still break somewhere.
  if (last <= 0 || trimmed.indexOf(' ') === last) return text;
  return `${trimmed.slice(0, last)}${NBSP}${trimmed.slice(last + 1)}${text.slice(trimmed.length)}`;
}
