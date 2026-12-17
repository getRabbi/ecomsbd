/**
 * The running logo: what a person sees while something they asked for is on its way.
 *
 * The API is a long way from Bangladesh, so opening a page, changing a tab or a filter
 * and saving all take a moment. One small card with the hopping brand mark appears for
 * any of them, in the app and on the public site alike. Plain DOM, so it needs no
 * provider and works before React has drawn the next page:
 *
 * - `instrumentation-client.ts` holds it from the start of a navigation to its commit;
 * - `lib/api.ts` holds it while a write runs, `lib/useApi.ts` while a changed filter loads;
 * - {@link useLoaderWhile} is for anything else (sign-in talks to Supabase).
 *
 * A quick answer never shows it ({@link SHOW_AFTER_MS}) and a shown one never flickers
 * ({@link SHOW_AT_LEAST_MS}). It lets clicks through: nothing is blocked while it runs.
 */
export const SHOW_AFTER_MS = 180;
export const SHOW_AT_LEAST_MS = 450;
/** A navigation that never commits (a click some handler cancelled) lets go by itself. */
export const GIVE_UP_MS = 20_000;
export const LOGO_SRC = '/brand/logo-mark.png';

/**
 * `page`: a navigation. `data`: a save or a changed filter; left to the page's own mark
 * when it shows one. `open`: a page's first answers, for screens that have no mark of
 * their own: once a page has shown one, its slower side panels do not bring the card back.
 */
export type LoaderKind = 'page' | 'data' | 'open';

const held: Record<LoaderKind, number> = { page: 0, data: 0, open: 0 };
let marksOnPage = 0;
let markSeen = false;
let card: HTMLElement | null = null;
let timer: ReturnType<typeof setTimeout> | null = null;
let shownAt = 0;

function wanted(): boolean {
  if (held.page > 0) return true;
  return marksOnPage === 0 && (held.data > 0 || (held.open > 0 && !markSeen));
}

function loadingText(): string {
  let lang = document.querySelector('[data-site]')?.getAttribute('lang') ?? null;
  if (!lang) {
    try {
      lang = window.localStorage.getItem('ecomsbd.locale');
    } catch {}
  }
  return lang === 'bn' ? 'লোড হচ্ছে…' : 'Loading…';
}

/** The same markup as `components/Loader.tsx` draws, without React. */
function build(): HTMLElement {
  const root = document.createElement('div');
  root.className = 'logocard';
  root.setAttribute('role', 'status');
  root.dataset.testid = 'logo-card';
  const run = document.createElement('span');
  run.className = 'logorun';
  run.setAttribute('aria-hidden', 'true');
  const shadow = document.createElement('i');
  shadow.className = 'logorun__shadow';
  const mark = document.createElement('img');
  mark.className = 'logorun__mark';
  mark.src = LOGO_SRC;
  mark.alt = '';
  const ground = document.createElement('i');
  ground.className = 'logorun__ground';
  run.append(shadow, mark, ground);
  const text = document.createElement('span');
  text.className = 'logocard__text';
  text.textContent = loadingText();
  root.append(run, text);
  return root;
}

function sync(): void {
  if (typeof document === 'undefined') return;
  if (card !== null && marksOnPage > 0) {
    // The page that opened draws the logo itself: hand over, never two at once.
    if (timer !== null) clearTimeout(timer);
    timer = null;
    card.remove();
    card = null;
    return;
  }
  const want = wanted();
  if (want === (card !== null)) {
    // Already as it should be: drop a pending change the other way.
    if (timer !== null) clearTimeout(timer);
    timer = null;
    return;
  }
  if (timer !== null) return;
  const wait = want ? SHOW_AFTER_MS : Math.max(0, SHOW_AT_LEAST_MS - (Date.now() - shownAt));
  timer = setTimeout(() => {
    timer = null;
    if (wanted() && card === null) {
      card = build();
      document.body.append(card);
      shownAt = Date.now();
    } else if (!wanted() && card !== null) {
      card.remove();
      card = null;
    }
  }, wait);
}

/** Show the running logo until the returned function is called (safe to call twice). */
export function holdLoader(kind: LoaderKind = 'data'): () => void {
  if (typeof document === 'undefined') return () => undefined;
  held[kind] += 1;
  sync();
  let released = false;
  return () => {
    if (released) return;
    released = true;
    held[kind] -= 1;
    sync();
  };
}

/** `work` with the running logo: a "load more", a check, anything a button fetches. */
export function withLoader<T>(work: Promise<T>): Promise<T> {
  return work.finally(holdLoader());
}

/** How many marks the page draws itself (`LoadingMark`): the card stays away from data waits. */
export function setMarksOnPage(count: number): void {
  marksOnPage = count;
  if (count > 0) markSeen = true;
  sync();
}

const FIELD = 'textarea, input:not([type=search], [type=checkbox], [type=radio], [type=date], [type=range])';

/** A look-up that follows someone's typing must not put a card over the field they are in. */
export function isTyping(): boolean {
  const active = document.activeElement;
  return active !== null && (active.matches(FIELD) || (active.matches('input') && active.closest('[role=dialog]') !== null));
}

/** Reads the app makes for itself, on every page. */
const BACKGROUND_READ = /^\/(me|billing\/entitlements|notifications.*)$/;

/**
 * For `useApi`: the hold for one request, given the last question it answered. The same
 * question again (a timed refresh, a reload after a save) is silent; a new one is not.
 */
export function holdForRead(path: string, question: string, answered: string | null): () => void {
  if (answered === question || BACKGROUND_READ.test(path) || isTyping()) return () => undefined;
  return holdLoader(answered === null ? 'open' : 'data');
}

let endNavigation: (() => void) | null = null;

/** Hold from the start of a client navigation until the address changes (its commit). */
export function navigationStarted(url: string): void {
  const from = window.location.href;
  const to = new URL(url, from);
  endNavigation?.();
  if (to.origin !== window.location.origin || to.pathname + to.search === window.location.pathname + window.location.search) {
    return;
  }
  markSeen = marksOnPage > 0;
  const release = holdLoader('page');
  const started = Date.now();
  const poll = setInterval(() => {
    if (window.location.href !== from || Date.now() - started > GIVE_UP_MS) endNavigation?.();
  }, 60);
  endNavigation = () => {
    clearInterval(poll);
    release();
    endNavigation = null;
  };
}

/**
 * A plain link to another ecomsbd page (the public site → the app) loads a whole document:
 * hold until the browser swaps it. `next/link` cancels the click, so it never counts here.
 */
export function documentLinkClicked(event: MouseEvent): void {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const link = event.target instanceof Element ? event.target.closest('a[href]') : null;
  if (!(link instanceof HTMLAnchorElement) || link.hasAttribute('download') || (link.target && link.target !== '_self')) return;
  if (!/^https?:$/.test(link.protocol) || !/(^|\.)ecomsbd\.com$|^localhost$/.test(link.hostname)) return;
  const here = window.location;
  if (link.origin === here.origin && link.pathname === here.pathname && link.search === here.search) return;
  const release = holdLoader('page');
  // Back from the browser's page cache, or a link that turned out to be a file.
  window.addEventListener('pageshow', release, { once: true });
  setTimeout(release, GIVE_UP_MS);
}

/** Writes the person did not ask for (signals, read marks): no logo for them. */
const BACKGROUND_WRITE = /^\/(discovery\/(seller\/)?events|hire\/events|notifications\/.+)$/;

export function isBackgroundWrite(path: string): boolean {
  return BACKGROUND_WRITE.test(path);
}
