'use client';

import { config } from './config';
import { type AppName, createGetHub, type Read } from './get-hub';
import { expectAnswers, forgetAnswers, questionOf } from './last-answers';
import { holdLoader, isBackgroundWrite, withLoader } from './logo-loader';
import { withQuietRetry } from './retry';
import { getAccessToken, signOutHere } from './supabase';

/**
 * The only way this app reaches business data.
 *
 * Every screen goes through here, to the same FastAPI the mobile app uses, with
 * the same permissions, the same tenant scoping and the same audit trail. There
 * is no second backend, no route handler that queries a database, and no
 * Supabase table read anywhere in this client — so a permission the API
 * enforces cannot be bypassed by opening the web app instead of the phone.
 */

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly retryable: boolean;
  readonly details: Record<string, unknown> | null;

  constructor(
    status: number,
    code: string,
    message: string,
    options: { retryable?: boolean; details?: Record<string, unknown> | null } = {},
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.retryable = options.retryable ?? false;
    this.details = options.details ?? null;
  }

  /** Whether the caller should send the person back to sign in. */
  get isAuthFailure(): boolean {
    return this.status === 401;
  }

  get isPermissionFailure(): boolean {
    return this.status === 403;
  }
}

export interface Page<T> {
  items: T[];
  /** Opaque. Passed back verbatim; never parsed or constructed by the client. */
  next_cursor: string | null;
  has_more: boolean;
}

type Query = Record<string, string | number | boolean | null | undefined>;

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  query?: Query;
  body?: unknown;
  signal?: AbortSignal;
  /** Language for the API's own error copy. */
  locale?: string;
  /**
   * `html`: send `Accept: text/html` and return the body as text.
   * `blob`: return the body as a Blob (V4 WP3.3 call-intro playback).
   */
  responseType?: 'json' | 'html' | 'blob';
  /**
   * No seller session: the customer's confirm page (V4 WP2.3) calls the API's
   * public routes. No token is read or sent, and a 401 signs nobody out.
   */
  anonymous?: boolean;
}

function buildUrl(path: string, query?: Query): string {
  const base = config.apiBaseUrl.replace(/\/$/, '');
  const url = new URL(`${base}${path.startsWith('/') ? path : `/${path}`}`);
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== null && value !== '') {
      url.searchParams.set(key, String(value));
    }
  }
  return url.toString();
}

/** The UI's language (`ecomsbd.locale`, written by the session), for error messages. */
function uiLocale(): 'en' | 'bn' {
  try {
    return window.localStorage.getItem('ecomsbd.locale') === 'bn' ? 'bn' : 'en';
  } catch {
    return 'en';
  }
}

/** The API's error body as an ApiError, in the UI's language. */
function errorFromBody(status: number, raw: unknown): ApiError {
  let code = 'UNKNOWN';
  let message = `Request failed (${status})`;
  let retryable = false;
  let details: Record<string, unknown> | null = null;

  if (raw && typeof raw === 'object') {
    const body = raw as Record<string, unknown>;
    code = typeof body.code === 'string' ? body.code : code;
    retryable = body.retryable === true;
    details = (body.details as Record<string, unknown> | null) ?? null;
    // D7: the API carries both languages; show the one the UI is in.
    const localized = (uiLocale() === 'bn' ? body.message_bn : null) ?? body.message_en ?? body.message;
    if (typeof localized === 'string' && localized) {
      message = localized;
    }
  }
  // A non-JSON error body is a proxy or a gateway, not the API. The status
  // line is all there is, and inventing a friendlier message would hide it.
  return new ApiError(status, code, message, { retryable, details });
}

async function parseError(response: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    // Not the API's JSON: see errorFromBody.
  }
  return errorFromBody(response.status, body);
}

/** "This card was seen": sent all the time, and no screen shows it. */
const SIGNAL = /^\/(discovery\/(seller\/)?events|hire\/events)$/;

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const token = options.anonymous ? null : await getAccessToken();
  if (!token && !options.anonymous) {
    throw new ApiError(401, 'NOT_AUTHENTICATED', 'Please log in again.');
  }

  const accept = { html: 'text/html', blob: '*/*', json: 'application/json' };
  const headers: Record<string, string> = {
    Accept: accept[options.responseType ?? 'json'],
    'Accept-Language': options.locale ?? 'en',
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }

  const method = options.method ?? 'GET';
  if (method !== 'GET') {
    // A write may change what the shell's bootstrap answered.
    hub.forget();
  }
  // ...and what the last screens showed: forgotten before it is sent and again once it is
  // done, so no read from in between is kept.
  const changes = method !== 'GET' && !options.anonymous && !SIGNAL.test(path);
  if (changes) forgetAnswers();
  const send = () =>
    fetch(buildUrl(path, options.query), {
      method,
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
      // The API authenticates with the bearer token, not a cookie. Sending
      // credentials would invite CSRF on a cross-origin call for no benefit.
      credentials: 'omit',
      cache: 'no-store',
    });

  // Something the person did is being saved: the running logo until the answer.
  const release = method === 'GET' || isBackgroundWrite(path) ? () => undefined : holdLoader();
  let response: Response;
  try {
    response = method === 'GET' ? await withQuietRetry(send, options.signal) : await send();
  } finally {
    release();
    if (changes) forgetAnswers();
  }

  if (response.status === 401 && !options.anonymous) {
    // The session is gone or rejected. Clearing it locally stops every other
    // panel on the page from retrying with the same dead token.
    await signOutHere();
    throw new ApiError(401, 'NOT_AUTHENTICATED', 'Your session has ended. Please log in again.');
  }

  if (!response.ok) {
    throw await parseError(response);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  if (options.responseType === 'html') {
    return (await response.text()) as T;
  }
  if (options.responseType === 'blob') {
    return (await response.blob()) as T;
  }

  return (await response.json()) as T;
}

/** The API's unauthenticated routes (V4 WP2.3 confirm page). Same fetch path. */
export const publicApi = {
  get: <T>(path: string, signal?: AbortSignal) =>
    request<T>(path, { anonymous: true, signal }),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { anonymous: true, method: 'POST', body }),
};

/** A bare call to one of the API's own NDJSON routes (`/app/batch`, `/app/bootstrap`). */
async function streamCall(path: string, body?: unknown, query?: Query): Promise<Response> {
  const token = await getAccessToken();
  if (!token) {
    throw new ApiError(401, 'NOT_AUTHENTICATED', 'Please log in again.');
  }
  const headers: Record<string, string> = {
    Accept: 'application/x-ndjson',
    'Accept-Language': 'en',
    Authorization: `Bearer ${token}`,
  };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  return withQuietRetry(() =>
    fetch(buildUrl(path, query), {
      method: body === undefined ? 'GET' : 'POST',
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: 'omit',
      cache: 'no-store',
    }),
  );
}

/** A read as the API names it in a batch: `/v1/orders?limit=5`. */
function buildPart(path: string, query?: Query): string {
  const url = new URL(buildUrl(path, query));
  return `${url.pathname}${url.search}`;
}

/** Speed run 2: bootstrap + batched GETs (`lib/get-hub.ts`). */
const hub = createGetHub({
  one: (path, query, signal) => request(path, { query, signal }),
  partPath: (path, query) => {
    const part = buildPart(path, query);
    return part.startsWith('/v1/') && !part.startsWith('/v1/app/') ? part : null;
  },
  batch: (parts) => streamCall('/app/batch', { requests: parts }),
  boot: (app) => streamCall('/app/bootstrap', undefined, { app }),
  settle: async (status, body) => {
    if (status === 401) {
      await signOutHere();
      throw new ApiError(401, 'NOT_AUTHENTICATED', 'Your session has ended. Please log in again.');
    }
    if (status < 200 || status >= 300) throw errorFromBody(status, body);
    return status === 204 ? undefined : body;
  },
});

/** The app shell's first reads in one call; GETs for them share its answer. False: already started. */
export function startBootstrap(app: AppName, who: string, ahead: readonly Read[]): boolean {
  return hub.startBoot(app, who, ahead);
}

/** What the API kept of its last answers to these reads, for `useApi` to show until they answer. */
export function askLastAnswers(reads: readonly Read[]): void {
  const parts = reads.map(([path, query]) => buildPart(path, query));
  const questions = reads.map(([path, query]) => questionOf(path, query));
  const all = streamCall('/app/last', { requests: parts }).then(async (response): Promise<Record<string, unknown>> => {
    if (!response.ok) return {};
    const kept = (await response.json()) as Record<string, unknown>;
    return Object.fromEntries(questions.map((question, i) => [question, kept[parts[i] as string]]));
  });
  expectAnswers(questions, all);
}

/** Forget the bootstrap answers and the last screens (another tab switched the shop). */
export function forgetBootstrap(): void {
  hub.forget();
  forgetAnswers();
}

export const api = {
  get: <T>(path: string, query?: Query, signal?: AbortSignal) => hub.get<T>(path, query, signal),
  post: <T>(path: string, body?: unknown, query?: Query) =>
    request<T>(path, { method: 'POST', body, query }),
  patch: <T>(path: string, body?: unknown) => request<T>(path, { method: 'PATCH', body }),
  put: <T>(path: string, body?: unknown) => request<T>(path, { method: 'PUT', body }),
  delete: <T>(path: string) => request<T>(path, { method: 'DELETE' }),
};

/**
 * Send a file to the API as multipart form data, such as an import upload.
 *
 * The browser only carries the bytes: the API sniffs, parses and validates
 * them, so a large spreadsheet is never read into memory on this side. The
 * boundary header is left to the browser, which is the only thing that knows it.
 */
export async function upload<T>(path: string, form: FormData, signal?: AbortSignal): Promise<T> {
  const token = await getAccessToken();
  if (!token) {
    throw new ApiError(401, 'NOT_AUTHENTICATED', 'Please log in again.');
  }

  const response = await withLoader(fetch(buildUrl(path), {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}`, Accept: 'application/json' },
    body: form,
    signal,
    credentials: 'omit',
    cache: 'no-store',
  }).finally(forgetAnswers));

  if (response.status === 401) {
    await signOutHere();
    throw new ApiError(401, 'NOT_AUTHENTICATED', 'Your session has ended. Please log in again.');
  }
  if (!response.ok) {
    throw await parseError(response);
  }
  return (await response.json()) as T;
}

/**
 * Fetch an HTML document the API renders (V4 WP0.5 invoices and labels).
 *
 * Goes through {@link request} (same base URL, token and error handling) and
 * returns the body as text instead of parsing JSON.
 */
export function fetchHtml(
  path: string,
  options: { method?: 'GET' | 'POST'; body?: unknown; query?: Query } = {},
): Promise<string> {
  return request<string>(path, { ...options, responseType: 'html' });
}

/** Fetch a file the API serves to play in the page (V4 WP3.3 intro audio). */
export function fetchBlob(path: string): Promise<Blob> {
  return request<Blob>(path, { responseType: 'blob' });
}

/**
 * Download a file the API generates, such as an import's error rows.
 *
 * Kept separate from {@link request} because the response is a file rather than
 * JSON, and because the browser must be handed a blob it can save rather than a
 * parsed body.
 */
export async function download(path: string, fallbackName: string): Promise<void> {
  const token = await getAccessToken();
  if (!token) {
    throw new ApiError(401, 'NOT_AUTHENTICATED', 'Please log in again.');
  }

  const response = await withLoader(fetch(buildUrl(path), {
    headers: { Authorization: `Bearer ${token}` },
    credentials: 'omit',
    cache: 'no-store',
  }));
  if (!response.ok) {
    throw await parseError(response);
  }

  const disposition = response.headers.get('Content-Disposition') ?? '';
  const match = /filename="?([^"]+)"?/.exec(disposition);
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  try {
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = match?.[1] ?? fallbackName;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
  } finally {
    URL.revokeObjectURL(url);
  }
}
