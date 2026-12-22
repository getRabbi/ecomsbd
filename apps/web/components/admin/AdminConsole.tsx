'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type FormEvent,
  type ReactNode,
} from 'react';

import { AdminApiError, adminRequest } from '@/lib/admin-api';

/**
 * The admin console's frame: one sign-in for every page and the menu. The token lives in
 * this component's memory only, so it survives a click in the menu and is gone with the tab.
 */

type Identity = { label: string; role: string; permissions: string[] };
type Init = Parameters<typeof adminRequest>[2];

export interface Admin {
  token: string;
  identity: Identity;
  can: (permission: string) => boolean;
  call: <T>(path: string, init?: Init) => Promise<T>;
  signOut: () => void;
}

const Context = createContext<Admin | null>(null);

export function useAdmin(): Admin {
  const admin = useContext(Context);
  if (!admin) throw new Error('useAdmin outside the admin console');
  return admin;
}

const PAGES = [
  ['/admin/pricing', 'Pricing Book'],
  ['/admin/subscriptions', 'Plans'],
  ['/admin/payments', 'Payments'],
  ['/admin/promotions', 'Promotions'],
  ['/admin/coupons', 'Codes and credit'],
  ['/admin/promotions/review', 'Review queue'],
  ['/admin/access-requests', 'Verification'],
  ['/admin/early-access', 'Early access'],
  ['/admin/support', 'Support cases'],
  ['/admin/flags', 'Flags'],
  ['/admin/jobs', 'Failed jobs'],
] as const;

export function problem(caught: unknown): string {
  return caught instanceof Error ? caught.message : String(caught);
}

export function AdminConsole({ children }: { children: ReactNode }) {
  const path = usePathname();
  const [token, setToken] = useState<string | null>(null);
  const [identity, setIdentity] = useState<Identity | null>(null);
  const [input, setInput] = useState('');
  const [error, setError] = useState<string | null>(null);

  const admin = useMemo<Admin | null>(
    () =>
      token && identity
        ? {
            token,
            identity,
            can: (permission) => identity.permissions.includes(permission),
            call: (to, init) => adminRequest(token, to, init),
            signOut: () => {
              setToken(null);
              setIdentity(null);
            },
          }
        : null,
    [token, identity],
  );

  async function signIn(event: FormEvent) {
    event.preventDefault();
    const candidate = input.trim();
    if (!candidate) return;
    setError(null);
    try {
      setIdentity(await adminRequest<Identity>(candidate, '/me'));
      setToken(candidate);
      setInput('');
    } catch (caught) {
      setError(caught instanceof AdminApiError && caught.status === 401 ? 'That admin token was not accepted.' : problem(caught));
    }
  }

  if (!admin) {
    return (
      <main className="admin-gate">
        <section className="card card__body">
          <h1>ecomsbd admin</h1>
          <p className="card__hint">Sign in with your admin token. It stays in this tab only.</p>
          {/* POST: if it is sent before this page is ready, the token is not put in the address. */}
          <form className="form" method="post" autoComplete="off" onSubmit={(event) => void signIn(event)}>
            <label className="field">
              <span className="field__label">Admin token</span>
              <input
                className="input"
                type="password"
                // E10: no name a browser or a password manager pairs with a shop's sign-in.
                name="ops-access-key"
                autoComplete="off"
                data-1p-ignore=""
                data-lpignore="true"
                data-bwignore=""
                data-form-type="other"
                value={input}
                onChange={(event) => setInput(event.target.value)}
                data-testid="admin-token"
              />
            </label>
            <button className="btn btn--primary" type="submit" data-testid="admin-sign-in">
              Sign in
            </button>
          </form>
          {error ? (
            <p className="formerror" role="alert">
              {error}
            </p>
          ) : null}
        </section>
      </main>
    );
  }

  // The longest match wins, so the review queue does not also light up "Promotions".
  const here = PAGES.map(([href]) => href)
    .filter((href) => path === href || path.startsWith(`${href}/`))
    .sort((a, b) => b.length - a.length)[0];
  return (
    <Context.Provider value={admin}>
      <div className="admin">
        <nav className="admin__nav" aria-label="Admin">
          <strong>ecomsbd admin</strong>
          {PAGES.map(([href, label]) => (
            <Link key={href} href={href} aria-current={href === here ? 'page' : undefined}>
              {label}
            </Link>
          ))}
          <span className="card__hint">
            {admin.identity.label} · {admin.identity.role}
          </span>
          <button type="button" className="btn btn--ghost btn--sm" onClick={admin.signOut}>
            Sign out
          </button>
        </nav>
        <main className="admin__main">{children}</main>
      </div>
    </Context.Provider>
  );
}

/** One GET, read when the page opens and again after `reload()`. */
export function useAdminData<T>(path: string | null): { data: T | null; error: string | null; reload: () => void } {
  const { call } = useAdmin();
  const [state, setState] = useState<{ path: string; data: T | null; error: string | null } | null>(null);
  const [round, setRound] = useState(0);
  useEffect(() => {
    if (path === null) return undefined;
    let live = true;
    call<T>(path).then(
      (data) => live && setState({ path, data, error: null }),
      (caught: unknown) => live && setState((old) => ({ path, data: old?.path === path ? old.data : null, error: problem(caught) })),
    );
    return () => {
      live = false;
    };
  }, [call, path, round]);
  const reload = useCallback(() => setRound((n) => n + 1), []);
  const current = state?.path === path ? state : null;
  return { data: current?.data ?? null, error: current?.error ?? null, reload };
}

export function Problem({ text }: { text: string | null }) {
  return text ? (
    <p className="formerror" role="alert">
      {text}
    </p>
  ) : null;
}

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="field">
      <span className="field__label">{label}</span>
      {children}
      {hint ? <span className="field__hint">{hint}</span> : null}
    </label>
  );
}

export function save(name: string, text: string) {
  // The mark at the start makes Excel read Bangla as UTF-8.
  const url = URL.createObjectURL(new Blob(['\uFEFF', text], { type: 'text/csv;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}
