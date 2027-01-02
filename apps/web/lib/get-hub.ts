/**
 * Speed run 2 (2026-12-16): fewer calls on first paint.
 *
 * **Bootstrap.** The app shell asks `/v1/app/bootstrap` once for its own reads
 * (`/me`, entitlements, network access, the unread count, founding creators).
 * Until a moment after that answer lands, a GET for one of those keys is served
 * from it instead of the network, so the shell, the page and the badge that
 * each ask for `/me` or `/billing/entitlements` share one request.
 *
 * **Batch.** Other GETs sent within {@link BATCH_WINDOW_MS} of each other (one
 * render's effects) travel as one `POST /v1/app/batch`. The API streams each
 * part back as it is ready, so a slow part never holds a fast one. Identical
 * reads in one window share one part.
 *
 * Both are only transport: every part is the real route on the API, with its
 * own status and error body. A batch or bootstrap that fails as a whole (an
 * older API, a network error) falls back to plain requests, so a screen can
 * never end up worse off than before. Any write forgets the bootstrap answers.
 *
 * Pure (no React, no config): `lib/api.ts` wires in the transports.
 */

export type Query = Record<string, string | number | boolean | null | undefined>;
export type AppName = 'network' | 'studio' | 'workstation';

/** One NDJSON line of the API's answer. */
export interface Part {
  i: number;
  key?: string;
  status: number;
  body: unknown;
}

/** GETs closer together than this share one batch. */
export const BATCH_WINDOW_MS = 10;
/** The API's limit per batch (`MAX_PARTS`). */
export const MAX_PARTS = 12;
/** How long a bootstrap answer is reused after it lands. */
export const BOOT_KEEP_MS = 3000;

/** A GET: its path, and its query as the screen writes it. */
export type Read = readonly [path: string, query?: Query];

/** `/v1/app/bootstrap` keys → the client path and query they answer. */
export function bootKeys(app: AppName): Record<string, [string, Query]> {
  const keys: Record<string, [string, Query]> = {
    me: ['/me', {}],
    entitlements: ['/billing/entitlements', {}],
    network_access: ['/network/access', {}],
    unread_count: ['/notifications/unread-count', { app }],
  };
  if (app === 'network') keys.founding = ['/network/founding', {}];
  return keys;
}

/** The same read gets the same key, whatever the order or the empty values. */
export function canonicalKey(path: string, query?: Query): string {
  const entries = Object.entries(query ?? {})
    .filter(([, value]) => value !== undefined && value !== null && value !== '')
    .map(([key, value]): [string, string] => [key, String(value)])
    .sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
  return `${path}|${JSON.stringify(entries)}`;
}

/** Calls `onPart` for each NDJSON line as it arrives. */
export async function readParts(response: Response, onPart: (part: Part) => void): Promise<void> {
  const emit = (line: string) => {
    if (!line.trim()) return;
    try {
      onPart(JSON.parse(line) as Part);
    } catch {
      // A torn line: its part falls back to a plain request.
    }
  };
  const reader = response.body?.getReader?.();
  if (!reader) {
    (await response.text()).split('\n').forEach(emit);
    return;
  }
  const decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done });
    let newline = buffer.indexOf('\n');
    while (newline >= 0) {
      emit(buffer.slice(0, newline));
      buffer = buffer.slice(newline + 1);
      newline = buffer.indexOf('\n');
    }
    if (done) break;
  }
  emit(buffer);
}

interface Deferred {
  promise: Promise<unknown>;
  resolve: (value: unknown) => void;
}

function deferred(): Deferred {
  let resolve!: (value: unknown) => void;
  const promise = new Promise<unknown>((done) => {
    resolve = done;
  });
  // A shared answer nobody ends up reading must not report an unhandled rejection.
  promise.catch(() => {});
  return { promise, resolve };
}

function abortable<T>(promise: Promise<T>, signal?: AbortSignal): Promise<T> {
  if (!signal) return promise;
  if (signal.aborted) return Promise.reject(signal.reason ?? new DOMException('Aborted', 'AbortError'));
  return new Promise<T>((resolve, reject) => {
    const onAbort = () => reject(signal.reason ?? new DOMException('Aborted', 'AbortError'));
    signal.addEventListener('abort', onAbort, { once: true });
    promise.then(
      (value) => {
        signal.removeEventListener('abort', onAbort);
        resolve(value);
      },
      (error: unknown) => {
        signal.removeEventListener('abort', onAbort);
        reject(error);
      },
    );
  });
}

export interface HubDeps {
  /** A plain request (the fallback, and a lone GET). */
  one: (path: string, query?: Query, signal?: AbortSignal) => Promise<unknown>;
  /** `/v1/...?...` for the batch, or null when this read cannot go in one. */
  partPath: (path: string, query?: Query) => string | null;
  /** `POST /v1/app/batch` with these part paths. */
  batch: (parts: string[]) => Promise<Response>;
  /** `GET /v1/app/bootstrap?app=`. */
  boot: (app: AppName) => Promise<Response>;
  /** A part's answer as a request would give it: the body, or a thrown ApiError. */
  settle: (status: number, body: unknown) => Promise<unknown>;
  windowMs?: number;
  keepMs?: number;
  now?: () => number;
}

interface Queued {
  path: string;
  query?: Query;
  part: string;
  answer: Deferred;
}

export interface GetHub {
  get: <T>(path: string, query?: Query, signal?: AbortSignal) => Promise<T>;
  /** `who`: the signed-in user. The same start again does nothing while its answers are fresh. */
  startBoot: (app: AppName, who?: string, ahead?: readonly Read[]) => boolean;
  forget: () => void;
}

export function createGetHub(deps: HubDeps): GetHub {
  const windowMs = deps.windowMs ?? BATCH_WINDOW_MS;
  const keepMs = deps.keepMs ?? BOOT_KEEP_MS;
  const now = deps.now ?? (() => Date.now());
  const booted = new Map<string, { answer: Deferred; landedAt: number | null }>();
  let started: string | null = null;
  let queue: Queued[] = [];
  let timer: ReturnType<typeof setTimeout> | null = null;

  const fallback = (item: { path: string; query?: Query; answer: Deferred }) => {
    item.answer.resolve(deps.one(item.path, item.query));
  };

  const flush = () => {
    timer = null;
    const items = queue;
    queue = [];
    if (items.length === 0) return;
    const [first] = items;
    if (items.length === 1 && first) {
      fallback(first);
      return;
    }
    const open = new Set(items.map((_, i) => i));
    void deps
      .batch(items.map((item) => item.part))
      .then(async (response) => {
        if (!response.ok) throw new Error(`batch ${response.status}`);
        await readParts(response, (part) => {
          const item = items[part.i];
          if (!item || !open.delete(part.i)) return;
          item.answer.resolve(deps.settle(part.status, part.body));
        });
      })
      .catch(() => {})
      .finally(() => {
        for (const i of open) {
          const item = items[i];
          if (item) fallback(item);
        }
      });
  };

  const enqueue = (path: string, query: Query | undefined, part: string): Promise<unknown> => {
    const same = queue.find((item) => item.part === part);
    if (same) return same.answer.promise;
    const item: Queued = { path, query, part, answer: deferred() };
    queue.push(item);
    if (queue.length >= MAX_PARTS) {
      if (timer !== null) clearTimeout(timer);
      flush();
    } else if (timer === null) {
      timer = setTimeout(flush, windowMs);
    }
    return item.answer.promise;
  };

  const get = <T>(path: string, query?: Query, signal?: AbortSignal): Promise<T> => {
    const hit = booted.get(canonicalKey(path, query));
    if (hit && (hit.landedAt === null || now() - hit.landedAt < keepMs)) {
      return abortable(hit.answer.promise as Promise<T>, signal);
    }
    const part = deps.partPath(path, query);
    if (part === null) return deps.one(path, query, signal) as Promise<T>;
    return abortable(enqueue(path, query, part) as Promise<T>, signal);
  };

  const startBoot = (app: AppName, who = '', ahead: readonly Read[] = []) => {
    // React may run the first render twice before it shows it: one app start, not two.
    const me = booted.get(canonicalKey('/me'));
    if (started === `${app}|${who}` && me && (me.landedAt === null || now() - me.landedAt < keepMs)) return false;
    started = `${app}|${who}`;
    const byKey = new Map<string, { path: string; query: Query; answer: Deferred }>();
    for (const [key, [path, query]] of Object.entries(bootKeys(app))) {
      const answer = deferred();
      const entry = { answer, landedAt: null as number | null };
      booted.set(canonicalKey(path, query), entry);
      byKey.set(key, { path, query, answer });
      answer.promise.then(
        () => (entry.landedAt = now()),
        () => (entry.landedAt = now()),
      );
    }
    // The screen's own first read leaves with the bootstrap instead of after it. The screen
    // still decides whether it may ask; an answer it never asks for is dropped.
    for (const [path, query] of ahead) {
      const part = deps.partPath(path, query);
      const answer = part === null ? deps.one(path, query) : enqueue(path, query, part);
      const entry = { answer: { promise: answer, resolve: () => {} }, landedAt: null as number | null };
      booted.set(canonicalKey(path, query), entry);
      const landed = () => {
        entry.landedAt = now();
      };
      answer.then(landed, landed);
    }
    void deps
      .boot(app)
      .then(async (response) => {
        if (!response.ok) throw new Error(`bootstrap ${response.status}`);
        await readParts(response, (part) => {
          const item = part.key ? byKey.get(part.key) : undefined;
          if (!item) return;
          byKey.delete(part.key as string);
          item.answer.resolve(deps.settle(part.status, part.body));
        });
      })
      .catch(() => {})
      .finally(() => {
        // Parts that never came: plain requests.
        for (const item of byKey.values()) fallback(item);
      });
    return true;
  };

  // Reads already handed out keep their answer; nothing new is served from it.
  const forget = () => booted.clear();

  return { get, startBoot, forget };
}

/**
 * What the seller's main screens ask first (seller final, S7), to be asked together with the
 * bootstrap: each is one long round trip less before the first real content. Only the plain
 * address: a filter or a tab asks for something else.
 */
const FIRST_READS: Record<string, readonly Read[]> = {
  '/home': [['/market/seller-home']],
  '/creators/explore': [['/creators/explore?sort=recommended&limit=1'], ['/discovery/seller/feed?surface=for_you']],
  '/creators/work': [['/market/listings', { results: true }]],
  '/creators/money': [['/market/seller-payments']],
  '/dashboard': [['/workstation/today']],
  '/studio': [['/market/creator/profile'], ['/market/today'], ['/market/creator/counts'], ['/market/earnings/summary']],
};

export function firstReads(pathname: string, search: string): readonly Read[] {
  return search ? [] : (FIRST_READS[pathname.replace(/\/+$/, '')] ?? []);
}

/**
 * Both Homes, and every read they make: what the API kept of the answers is on screen until the
 * new ones land. Each is in `PATHS` of the API's `last_answers.py`, in the words the screen uses.
 */
const HOMES: Record<string, readonly Read[]> = {
  '/home': [['/market/seller-home']],
  '/studio': [
    ['/network/access'],
    ['/market/creator/profile'],
    ['/market/creator/counts'],
    ['/market/today'],
    ['/market/earnings/summary'],
    ['/market/contracts'],
    ['/market/reviews/count'],
    ['/market/trust'],
    ['/network/profile-views'],
    ['/opportunities'],
    ['/discovery/feed', { surface: 'for_you', platform: 'web' }],
  ],
};

export function homeReads(pathname: string): readonly Read[] {
  return HOMES[pathname.replace(/\/+$/, '')] ?? [];
}

/** The app a first load lands in, before any shell has drawn (for the bootstrap). */
export function bootApp(pathname: string, kind: string | null, storedApp: string | null): AppName {
  const path = pathname.replace(/\/+$/, '') || '/';
  if (path === '/studio' || path.startsWith('/studio/')) return 'studio';
  if (/^\/(home|analytics|creators)(\/|$)/.test(path)) return 'network';
  if (/^\/(feedback|notifications|plans|pricing|subscription|team|upgrade|workstation)(\/|$)/.test(path)) {
    if (kind === 'CREATOR') return 'studio';
    return storedApp === 'workstation' ? 'workstation' : 'network';
  }
  return 'workstation';
}
