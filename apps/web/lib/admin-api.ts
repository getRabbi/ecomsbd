import { config } from './config';

/**
 * Pilot prep: the admin console's client. It talks to `/v1/admin/*` with an
 * `X-Admin-Token` and nothing else: no Supabase session, no cookie. The token
 * lives only in the page's memory, so closing or reloading the tab forgets it.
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

export class AdminApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function adminRequest<T>(
  token: string,
  path: string,
  init: { method?: 'GET' | 'POST' | 'PUT'; body?: unknown } = {},
): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json', 'X-Admin-Token': token };
  if (init.body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  const response = await fetch(`${config.apiBaseUrl}/admin${path}`, {
    method: init.method ?? 'GET',
    headers,
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
    credentials: 'omit',
    cache: 'no-store',
  });
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try {
      const body = (await response.json()) as { code?: unknown; message?: unknown; message_en?: unknown };
      const text = body.message_en ?? body.message;
      if (typeof text === 'string' && text) {
        message = `${response.status} ${typeof body.code === 'string' ? body.code : ''}: ${text}`;
      }
    } catch {
      // A non-JSON error body: the status line is all there is.
    }
    throw new AdminApiError(response.status, message);
  }
  return (await response.json()) as T;
}
