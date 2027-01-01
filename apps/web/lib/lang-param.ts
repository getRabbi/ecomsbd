/**
 * D8: the language crosses from ecomsbd.com to the app with the link (`?lang=bn`), because each
 * address keeps its own storage. The app stores it once and takes it out of the address, so a
 * link somebody copies later does not change the reader's language.
 */
export function takeLang(search: string): { lang: 'en' | 'bn' | null; search: string } {
  const params = new URLSearchParams(search);
  if (!params.has('lang')) return { lang: null, search };
  const value = params.get('lang');
  params.delete('lang');
  const rest = params.toString();
  return { lang: value === 'bn' || value === 'en' ? value : null, search: rest ? `?${rest}` : '' };
}
