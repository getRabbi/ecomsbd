'use client';

import { usePathname, useRouter } from 'next/navigation';
import {
  createContext,
  Suspense,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type FormEvent,
  type ReactNode,
} from 'react';

import HoverLink from '@/components/HoverLink';
import { Icon } from '@/components/icons';
import { LogoLoader } from '@/components/Loader';
import { AdminApiError, adminRequest, type AdminInit } from '@/lib/admin-api';
import { panelBase } from '@/lib/admin-links';
import { currentPage, menuFor, type QueueKey } from '@/lib/admin-menu';

import { ShopSearch } from './parts';
import { useQuietSignOut } from './useQuietSignOut';

/**
 * The staff panel's frame: who is here, the menu, and one `call` for every page.
 *
 * The login in front of the panel proves an e-mail address and the API knows its role, so the
 * panel opens by itself and a reload stays signed in. The emergency key is for the day that
 * does not work: it stays in this component's memory only, and is gone with the tab.
 */

type Identity = { label: string; role: string; by_email: boolean; permissions: string[] };
type Waiting = { key: QueueKey; count: number; oldest_at: string | null };
export type HomeAnswer = { waiting: Waiting[]; numbers: Record<string, number>; at: string };

export interface Admin {
  identity: Identity;
  can: (permission: string) => boolean;
  call: <T>(path: string, init?: AdminInit) => Promise<T>;
  /** A page of the panel, `/payments`, at the address the panel has in this browser. */
  href: (page: string) => string;
  /** The panel's own address: an invitation needs it, and only the browser knows it. */
  base: string;
  signOut: () => void;
  /** What waits, for the menu and the first page. `null` until it is read. */
  home: HomeAnswer | null;
  homeError: string | null;
  refreshHome: () => void;
}

const Context = createContext<Admin | null>(null);

export function useAdmin(): Admin {
  const admin = useContext(Context);
  if (!admin) throw new Error('useAdmin outside the admin console');
  return admin;
}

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
  const [home, setHome] = useState<HomeAnswer | null>(null);
  const [homeError, setHomeError] = useState<string | null>(null);
  const [homeRound, setHomeRound] = useState(0);
  const refreshHome = useCallback(() => setHomeRound((n) => n + 1), []);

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

  // Read again after every change that was saved, and when the tab comes back after a while.
  useEffect(() => {
    if (!identity) return undefined;
    let live = true;
    adminRequest<HomeAnswer>(token, '/home').then(
      (answer) => {
        if (!live) return;
        setHome(answer);
        setHomeError(null);
      },
      (caught: unknown) => live && setHomeError(problem(caught)),
    );
    const read = Date.now();
    const back = () => {
      if (document.visibilityState === 'visible' && Date.now() - read > 120_000) refreshHome();
    };
    document.addEventListener('visibilitychange', back);
    return () => {
      live = false;
      document.removeEventListener('visibilitychange', back);
    };
  }, [identity, token, homeRound, refreshHome]);


  // Its own callback: pages read again when `call` changes, and `home` changes often.
  const call = useCallback(
    async <T,>(to: string, init?: AdminInit): Promise<T> => {
      try {
        const answer = await adminRequest<T>(token, to, init);
        setEnded(false);
        if (init?.method) refreshHome();
        return answer;
      } catch (caught) {
        if (caught instanceof AdminApiError && caught.status === 401) setEnded(true);
        throw caught;
      }
    },
    [token, refreshHome],
  );

  const admin = useMemo<Admin | null>(
    () =>
      identity
        ? {
            identity,
            can: (permission) => identity.permissions.includes(permission),
            call,
            href: (page) => (page === '/' ? base : `${base}${page}`),
            base,
            signOut,
            home,
            homeError,
            refreshHome,
          }
        : null,
    [call, identity, base, signOut, home, homeError, refreshHome],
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

  return (
    <Context.Provider value={admin}>
      <div className="admin">
        <Menu key={path} path={path.slice(base.length)} />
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
          <Suspense fallback={<LogoLoader label="Loading…" />}>{children}</Suspense>
        </main>
      </div>
    </Context.Provider>
  );
}

/** The menu and the bar over the page. On a phone the menu is a drawer; a new page closes it (`key`). */
function Menu({ path }: { path: string }) {
  const { can, href, home, identity, signOut } = useAdmin();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const here = currentPage(path);
  const count = (keys: readonly QueueKey[] = []) => (home?.waiting ?? []).reduce((sum, row) => (keys.includes(row.key) ? sum + row.count : sum), 0);
  useEffect(() => {
    if (!open) return undefined;
    const close = (event: KeyboardEvent) => event.key === 'Escape' && setOpen(false);
    document.addEventListener('keydown', close);
    return () => document.removeEventListener('keydown', close);
  }, [open]);
  return (
    <>
      <header className="admin__bar">
        <button type="button" className="btn btn--ghost btn--sm admin__menubutton" aria-expanded={open} aria-controls="admin-menu" aria-label="Menu" onClick={() => setOpen(!open)} data-testid="admin-menu-button">
          <Icon name={open ? 'close' : 'menu'} />
        </button>
        {can('admin.tenant_read') ? <ShopSearch compact label="Find a shop or creator" onPick={(shop) => router.push(`${href('/shops/one')}?id=${shop.tenant_id}`)} /> : null}
        <span className="admin__who">
          {identity.label} · {identity.role}
        </span>
        <button type="button" className="btn btn--ghost btn--sm" onClick={signOut}>
          <Icon name="signOut" size={16} /> <span>Sign out</span>
        </button>
      </header>
      {open ? <button type="button" className="admin__shade" aria-label="Close the menu" onClick={() => setOpen(false)} /> : null}
      <nav className="admin__nav" id="admin-menu" aria-label="Admin" data-open={open || undefined}>
        <strong className="admin__brand">ecomsbd admin</strong>
        {menuFor(can).map((group) => (
          <div key={group.name} className="admin__group">
            {group.name !== 'Home' ? <span className="admin__grouphead">{group.name}</span> : null}
            {group.pages.map(({ page, label, waits }, at) => {
              const waiting = count(waits);
              return (
                <HoverLink key={page} href={href(page)} aria-current={page === here ? 'page' : undefined}>
                  {at === 0 ? <Icon name={group.icon} size={16} /> : <span className="admin__noicon" />}
                  <span>{label}</span>
                  {waiting > 0 ? (
                    <span className="admin__count" data-testid={`waiting-${page.slice(1)}`} title={`${waiting} waiting`}>
                      {waiting > 99 ? '99+' : waiting}
                    </span>
                  ) : null}
                </HoverLink>
              );
            })}
          </div>
        ))}
      </nav>
    </>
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

export function save(name: string, text: string, type: 'text/csv' | 'application/json' = 'text/csv') {
  // The mark at the start makes Excel read Bangla as UTF-8.
  const url = URL.createObjectURL(new Blob(type === 'text/csv' ? ['\uFEFF', text] : [text], { type: `${type};charset=utf-8` }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}
