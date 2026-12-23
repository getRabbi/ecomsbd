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

import { LogoLoader } from '@/components/Loader';
import { AdminApiError, adminRequest } from '@/lib/admin-api';
import { panelBase } from '@/lib/admin-links';

import { useQuietSignOut } from './useQuietSignOut';

/**
 * The staff panel's frame: who is here, the menu, and one `call` for every page.
 *
 * The login in front of the panel proves an e-mail address and the API knows its role, so the
 * panel opens by itself and a reload stays signed in. The emergency key is for the day that
 * does not work: it stays in this component's memory only, and is gone with the tab.
 */

type Identity = { label: string; role: string; by_email: boolean; permissions: string[] };
type Init = Parameters<typeof adminRequest>[2];

export interface Admin {
  identity: Identity;
  can: (permission: string) => boolean;
  call: <T>(path: string, init?: Init) => Promise<T>;
  /** A page of the panel, `/payments`, at the address the panel has in this browser. */
  href: (page: string) => string;
  /** The panel's own address: an invitation needs it, and only the browser knows it. */
  base: string;
  signOut: () => void;
}

const Context = createContext<Admin | null>(null);

export function useAdmin(): Admin {
  const admin = useContext(Context);
  if (!admin) throw new Error('useAdmin outside the admin console');
  return admin;
}

/** Page, name, and what a person needs to see it. */
const PAGES = [
  ['/pricing', 'Pricing Book', 'admin.billing_read'],
  ['/subscriptions', 'Plans', 'admin.billing_read'],
  ['/payments', 'Payments', 'admin.billing_read'],
  ['/promotions', 'Promotions', 'admin.billing_read'],
  ['/coupons', 'Codes and credit', 'admin.billing_read'],
  ['/promotions/review', 'Review queue', 'admin.billing_read'],
  ['/access-requests', 'Verification', 'admin.pilot_manage'],
  ['/early-access', 'Early access', 'admin.pilot_manage'],
  ['/support', 'Support cases', 'admin.tenant_read'],
  ['/flags', 'Flags', 'admin.ops_read'],
  ['/jobs', 'Failed jobs', 'admin.ops_read'],
  ['/people', 'People', 'admin.people_manage'],
] as const;

export function problem(caught: unknown): string {
  return caught instanceof Error ? caught.message : String(caught);
}

/** Ends the login itself, for every tab, and comes back to it. */
function endLogin(base: string) {
  // Cloudflare's own address on this host, not a page of this app.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  window.location.assign(`/cdn-cgi/access/logout?returnTo=${encodeURIComponent(window.location.origin + base)}`);
}

export function AdminConsole({ children }: { children: ReactNode }) {
  const path = usePathname();
  const base = panelBase(path);
  const [token, setToken] = useState<string | null>(null);
  const [identity, setIdentity] = useState<Identity | null>(null);
  /** Nobody yet: `null` while the API is asked, then why it said no. */
  const [closed, setClosed] = useState<{ stranger: boolean; error: string | null } | null>(null);
  const [ended, setEnded] = useState(false);

  useEffect(() => {
    let live = true;
    adminRequest<Identity>(null, '/me').then(
      (who) => live && setIdentity(who),
      (caught: unknown) => {
        const status = caught instanceof AdminApiError ? caught.status : 0;
        if (live) setClosed({ stranger: status === 403, error: status === 401 || status === 403 ? null : problem(caught) });
      },
    );
    return () => {
      live = false;
    };
  }, []);

  const signOut = useCallback(() => {
    if (identity?.by_email) {
      endLogin(base);
      return;
    }
    setToken(null);
    setIdentity(null);
    setClosed({ stranger: false, error: null });
  }, [identity, base]);
  useQuietSignOut(identity !== null, signOut);

  const admin = useMemo<Admin | null>(
    () =>
      identity
        ? {
            identity,
            can: (permission) => identity.permissions.includes(permission),
            call: async (to, init) => {
              try {
                const answer = await adminRequest<never>(token, to, init);
                setEnded(false);
                return answer;
              } catch (caught) {
                if (caught instanceof AdminApiError && caught.status === 401) setEnded(true);
                throw caught;
              }
            },
            href: (page) => `${base}${page}`,
            base,
            signOut,
          }
        : null,
    [token, identity, base, signOut],
  );

  if (!admin) {
    if (!closed) {
      return (
        <main className="admin-gate">
          <LogoLoader label="Opening the panel…" />
        </main>
      );
    }
    return (
      <Gate
        stranger={closed.stranger}
        failed={closed.error}
        otherEmail={() => endLogin(base)}
        onKey={async (candidate) => {
          setIdentity(await adminRequest<Identity>(candidate, '/me'));
          setToken(candidate);
        }}
      />
    );
  }

  const pages = PAGES.filter(([, , needs]) => admin.can(needs));
  // The longest match wins, so the review queue does not also light up "Promotions".
  const here = pages
    .map(([page]) => admin.href(page))
    .filter((href) => path === href || path.startsWith(`${href}/`))
    .sort((a, b) => b.length - a.length)[0];
  return (
    <Context.Provider value={admin}>
      <div className="admin">
        <nav className="admin__nav" aria-label="Admin">
          <strong>ecomsbd admin</strong>
          {pages.map(([page, label]) => (
            <Link key={page} href={admin.href(page)} aria-current={admin.href(page) === here ? 'page' : undefined}>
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
        <main className="admin__main">
          {ended ? (
            // What is written on the page stays: the login is shared by the tabs of this browser.
            <p className="formerror" role="alert" data-testid="admin-ended">
              Your sign-in has ended.{' '}
              <a href={base} target="_blank" rel="noopener" style={{ textDecoration: 'underline' }}>
                Sign in again in a new tab
              </a>
              , then go on here.
            </p>
          ) : null}
          {children}
        </main>
      </div>
    </Context.Provider>
  );
}

function Gate({
  stranger,
  failed,
  otherEmail,
  onKey,
}: {
  stranger: boolean;
  failed: string | null;
  otherEmail: () => void;
  onKey: (candidate: string) => Promise<void>;
}) {
  const [input, setInput] = useState('');
  const [error, setError] = useState(failed);

  async function signIn(event: FormEvent) {
    event.preventDefault();
    const candidate = input.trim();
    if (!candidate) return;
    setError(null);
    try {
      await onKey(candidate);
    } catch (caught) {
      setError(caught instanceof AdminApiError && caught.status === 401 ? 'That key was not accepted.' : problem(caught));
    }
  }

  return (
    <main className="admin-gate">
      <section className="card card__body">
        <h1>ecomsbd admin</h1>
        {stranger ? (
          <>
            <p data-testid="admin-stranger">This e-mail address has no access here. Ask a SUPERADMIN to add it, then reload.</p>
            <button type="button" className="btn" onClick={otherEmail}>
              Use another e-mail address
            </button>
          </>
        ) : null}
        <p className="card__hint">Emergency key: only for when the sign-in by e-mail does not work. It stays in this tab.</p>
        {/* POST: if it is sent before this page is ready, the key is not put in the address. */}
        <form className="form" method="post" autoComplete="off" onSubmit={(event) => void signIn(event)}>
          <label className="field">
            <span className="field__label">Emergency key</span>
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
