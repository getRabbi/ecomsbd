import { apiRoot } from './admin-links';
import { config } from './config';

/**
 * The staff panel's client. It talks to the API's `/admin/*` through the panel's own
 * address (`lib/panel-route.ts`), where the login in front of the panel adds who is asking.
 * No Supabase session. The emergency key, when one is typed in, lives only in the console's
 * memory, so closing or reloading the tab forgets it.
 */

export type AdminWorkspace = { tenant_id: string; name: string; kind: string; is_test: boolean };

export type EarlyAccessRow = {
  id: string;
  user_id: string;
  name: string | null;
  email: string | null;
  feature: string;
  channel_links: string[];
  requested_at: string;
  status: 'PENDING' | 'APPROVED' | 'DECLINED';
  decided_at: string | null;
  decided_by: string | null;
  decidable: boolean;
  workspaces: AdminWorkspace[];
};

export type Decision = EarlyAccessRow & {
  changed: boolean;
  notice: { email: string; in_app: boolean };
};

/** WP "Two personas": one queue for shops and creators (`GET /v1/admin/access-requests`). */
export type AccessRow = {
  source: 'workspace' | 'waitlist';
  tenant_id: string | null;
  request_id?: string;
  kind: 'SELLER' | 'CREATOR';
  name: string | null;
  status: 'REQUESTED' | 'APPROVED' | 'DECLINED' | 'NONE';
  requested_at: string | null;
  note: string | null;
  decided_at?: string | null;
  decided_by?: string | null;
  reason?: string | null;
  channel_links?: string[];
  invited_by: { tenant_id: string; name: string } | null;
  owner: { name: string | null; email: string | null };
  checklist: { profile_complete: boolean; channel_connected: boolean; rate_card: boolean } | null;
  complete: boolean;
  /** R2 R3: the verification checklist's open items (workspace rows). */
  missing?: string[];
  channels: number;
  is_test: boolean;
};

export type AccessDecision = {
  tenant_id: string;
  name: string;
  status: AccessRow['status'];
  reason: string | null;
  changed: boolean;
  notice: { email: string; in_app: boolean };
};

export class AdminApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export type AdminInit = {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH';
  /** Sent as JSON; a `FormData` goes as a form with its file. */
  body?: unknown;
  /** `blob` for a picture. */
  as?: 'json' | 'blob';
};

export async function adminRequest<T>(token: string | null, path: string, init: AdminInit = {}): Promise<T> {
  const { root, direct } = apiRoot(window.location.pathname, config.apiBaseUrl);
  const headers: Record<string, string> = { Accept: init.as === 'blob' ? 'image/*' : 'application/json' };
  if (token) headers['X-Admin-Token'] = token;
  // With this the login answers an ended session with a 401 instead of its own page.
  if (!direct) headers['X-Requested-With'] = 'XMLHttpRequest';
  const form = init.body instanceof FormData ? init.body : null;
  if (init.body !== undefined && !form) {
    headers['Content-Type'] = 'application/json';
  }
  const response = await fetch(`${root}${path}`, {
    method: init.method ?? 'GET',
    headers,
    body: form ?? (init.body === undefined ? undefined : JSON.stringify(init.body)),
    // The login's cookie belongs to the panel's address and never leaves it.
    credentials: direct ? 'omit' : 'same-origin',
    redirect: 'manual',
    cache: 'no-store',
  });
  if (response.type === 'opaqueredirect') throw new AdminApiError(401, 'Your sign-in has ended.');
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try {
      const body = (await response.json()) as {
        code?: unknown;
        message?: unknown;
        message_en?: unknown;
        details?: { fields?: { field?: string; reason?: string }[] };
      };
      const text = body.message_en ?? body.message;
      if (typeof text === 'string' && text) {
        const at = (body.details?.fields ?? []).map((field) => `${field.field}: ${field.reason}`).join('; ');
        message = `${response.status} ${typeof body.code === 'string' ? body.code : ''}: ${text}${at ? ` (${at})` : ''}`;
      }
    } catch {
      // A non-JSON error body: the status line is all there is.
    }
    throw new AdminApiError(response.status, message);
  }
  return (await (init.as === 'blob' ? response.blob() : response.json())) as T;
}
