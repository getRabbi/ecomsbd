/** The column name of each cell of a row; a cell over several columns, or under a nameless one, has none. */
export function cellNames(heads: readonly { text: string; span: number }[], spans: readonly number[]): string[] {
  const columns = heads.flatMap((head) => Array.from({ length: head.span }, () => head.text));
  let at = 0;
  return spans.map((span) => {
    const name = span === 1 ? (columns[at] ?? '') : '';
    at += span;
    return name;
  });
}
