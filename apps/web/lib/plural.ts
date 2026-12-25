/**
 * `{n|click|clicks}` in a text: the first word when `n` is 1, else the second. English
 * needs it; Bangla has one form for both.
 */
export function plural(text: string, vars: Record<string, string | number>): string {
  return text.replace(/\{(\w+)\|([^|{}]*)\|([^|{}]*)\}/g, (_, name: string, one: string, many: string) =>
    String(vars[name]) === '1' ? one : many,
  );
}
