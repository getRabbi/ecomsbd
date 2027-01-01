/** Hands a file made on the page to the browser. */
export function downloadCsv(name: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/csv;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  // Freed a moment later: some browsers start reading it after the click returns.
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
