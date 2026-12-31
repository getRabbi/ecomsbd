'use client';

import dynamic from 'next/dynamic';

import Link from './HoverLink';
import { usePathname, useRouter } from 'next/navigation';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from 'react';

import { CommandPalette } from '@/components/CommandPalette';
import { Icon, type IconName } from '@/components/icons';
import { LogoLoader } from '@/components/Loader';
import { SectionTabs } from '@/components/network/SectionTabs';
import { initialOf, roleLabel } from '@/components/ShopSetup';
import { BrandMark, LocaleToggle } from '@/components/ui';
import { api, type Page } from '@/lib/api';
import type { StringKey } from '@/lib/i18n';
import { workspaceKind } from '@/lib/me';
import { activeHref, homeHref, navFor, visibleNav, type AppName } from '@/lib/nav';
import { hrefFor, NOTIFICATIONS_CHANGED, useUnreadCount, type AppNotification } from '@/lib/notifications';
import { navPath, personaLinks } from '@/lib/personas';
import { parentOf, sectionTabsOf } from '@/lib/section-nav';
import { readPref, useMediaQuery, usePersistedFlag, writePref } from '@/lib/prefs';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

/**
 * The desktop frame: a persistent navy sidebar, a global top bar, and a content
 * area that owns its own scrolling.
 *
 * The sidebar is grouped the way a shop is staffed — the daily desk, the money
 * desk, growth, running the shop — so a role that cannot see Money loses a
 * labelled section rather than leaving a hole in a list. Below 1200px it folds
 * to an icon rail; below 900px it becomes a drawer behind a menu button.
 *
 * The top bar carries what applies on every screen: which shop this is, search
 * and quick actions, notifications, language and the account.
 *
 * Network-first (D2, D4, D5): one frame, three apps. The Network (`/home`,
 * `/creators/*`) is the seller's first screen; the Workstation (`/dashboard`,
 * `/orders` …) is its own app behind a top-bar button, with "← Network" to come
 * back; the Creator Studio has its own name and accent (`data-persona="creator"`).
 * Nothing in the frame is drawn from defaults: until `/me` answers the shop
 * switcher is an empty placeholder, and a route group's layout shows
 * `ShellSkeleton` when it does not know the workspace's kind yet.
 */

/** The Studio's balance; a shop's pages never load it. */
const BalanceChip = dynamic(() => import('@/components/studio/BalanceChip'), { ssr: false });

/** Session storage: which app the member came from, for the shared pages (team, plans …). */
export const APP_KEY = 'ecomsbd.app';

/** R2 F3: the app whose frame is drawn, for pages shared by all apps (notifications). */
const ShellAppContext = createContext<AppName>('network');
export function useShellApp(): AppName {
  return useContext(ShellAppContext);
}

const HOME: Record<AppName, string> = { network: '/home', workstation: '/dashboard', studio: '/studio' };

const COLLAPSED_KEY = 'ecomsbd.sidebar.collapsed';

function isEditable(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) {
    return false;
  }
  return (
    target.isContentEditable ||
    target.tagName === 'INPUT' ||
    target.tagName === 'TEXTAREA' ||
    target.tagName === 'SELECT'
  );
}

/** Close a popover on an outside click or Escape. */
function useDismiss(open: boolean, ref: RefObject<HTMLElement | null>, onClose: () => void) {
  useEffect(() => {
    if (!open) {
      return;
    }
    const onPointer = (event: MouseEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node)) {
        onClose();
      }
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };
    document.addEventListener('mousedown', onPointer);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onPointer);
      document.removeEventListener('keydown', onKey);
    };
  }, [open, ref, onClose]);
}

function Sidebar({
  app,
  collapsed,
  canCollapse,
  onToggleCollapsed,
  onNavigate,
  unread,
  drawer,
}: {
  app: AppName;
  collapsed: boolean;
  canCollapse: boolean;
  /** S2: on a phone the sidebar is a drawer: open, closed (inert) or not a drawer. */
  drawer?: 'open' | 'closed';
  onToggleCollapsed: () => void;
  onNavigate: () => void;
  unread: number;
}) {
  const pathname = usePathname();
  const { t } = useSession();
  const { permissions } = useShop();
  const groups = visibleNav(navFor(app), permissions);
  const studio = app === 'studio';
  // S1: the word under the logo names the app: Seller, Creator or Workstation.
  const tagline = t(studio ? 'shell.creatorTagline' : app === 'network' ? 'shell.networkTagline' : 'shell.workstationTagline');
  const path = navPath(pathname);

  const ref = useRef<HTMLElement>(null);
  // S2: while the drawer is open, focus moves into it and Tab stays inside.
  useEffect(() => {
    if (drawer !== 'open') return;
    const aside = ref.current;
    if (!aside) return;
    const focusable = () =>
      Array.from(aside.querySelectorAll<HTMLElement>('a[href], button:not([disabled])')).filter((el) => el.offsetParent !== null);
    focusable()[0]?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Tab') return;
      const items = focusable();
      if (!items.length) return;
      const first = items[0]!;
      const last = items[items.length - 1]!;
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    aside.addEventListener('keydown', onKey);
    return () => aside.removeEventListener('keydown', onKey);
  }, [drawer]);

  return (
    <aside
      className="sidebar"
      ref={ref}
      id="app-drawer"
      inert={drawer === 'closed'}
      role={drawer ? 'dialog' : undefined}
      aria-modal={drawer === 'open' ? true : undefined}
      aria-label={drawer ? t('nav.main') : undefined}
      data-testid="app-drawer"
    >
      <div className="sidebar__head">
        <Link href={HOME[app]} className="sidebar__brand" onClick={onNavigate} data-testid="sidebar-brand">
          <BrandMark size={30} />
          <span className="sidebar__wordmark">
            <span className="sidebar__name">{t('app.name')}</span>
            <span className="sidebar__tagline">{tagline}</span>
          </span>
        </Link>
        {drawer ? (
          <button type="button" className="iconbtn sidebar__close" onClick={onNavigate} aria-label={t('nav.close')} data-testid="drawer-close">
            <Icon name="close" />
          </button>
        ) : null}
      </div>

      <nav className="sidebar__nav" aria-label={t('nav.main')}>
        {groups.map((group, _index, all) => (
          <div className="sidebar__group" key={group.labelKey}>
            <div className="sidebar__grouplabel">{t(group.labelKey)}</div>
            {group.items.map((item) => {
              const active = activeHref(path, all.flatMap((entry) => entry.items.map((link) => link.href))) === item.href;
              const label = t(item.labelKey);
              const badge = item.href === '/notifications' && unread > 0;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`navlink${active ? ' navlink--active' : ''}`}
                  aria-current={active ? 'page' : undefined}
                  title={collapsed ? label : undefined}
                  onClick={onNavigate}
                >
                  <Icon name={item.icon} />
                  <span className="navlink__label">{label}</span>
                  {badge ? (
                    <span className="navlink__badge" aria-label={t('top.unread', { count: unread })}>
                      {unread > 99 ? '99+' : unread}
                    </span>
                  ) : null}
                </Link>
              );
            })}
          </div>
        ))}
      </nav>

      {canCollapse ? (
        <div className="sidebar__footer">
          <button
            type="button"
            className="navlink sidebar__collapse"
            onClick={onToggleCollapsed}
            aria-label={collapsed ? t('nav.expand') : t('nav.collapse')}
            title={collapsed ? t('nav.expand') : undefined}
          >
            <Icon name={collapsed ? 'expand' : 'collapse'} />
            <span className="navlink__label">{t('nav.collapse')}</span>
          </button>
        </div>
      ) : null}
    </aside>
  );
}

function ShopSwitcher() {
  const { t } = useSession();
  const { me, current, can, switchShop } = useShop();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useDismiss(open, ref, close);

  const shops = me?.tenants ?? [];

  async function choose(id: string) {
    if (id === me?.tenant_id) {
      setOpen(false);
      return;
    }
    setBusy(true);
    setFailed(false);
    try {
      // D1: land on the new workspace's home (the Network or the Studio), never a
      // record of the old one.
      const target = shops.find((shop) => shop.id === id);
      await switchShop(id, homeHref(workspaceKind(target)));
    } catch {
      setFailed(true);
      setBusy(false);
    }
  }

  return (
    <div className="popoverwrap" ref={ref}>
      <button
        type="button"
        className="shopswitch"
        aria-haspopup="menu"
        aria-expanded={open}
        title={t('shop.switch')}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="shopavatar" aria-hidden="true">
          {current ? initialOf(current.name) : ''}
        </span>
        <span className="shopswitch__text">
          {current ? (
            <>
              <span className="shopswitch__name">{current.name}</span>
              <span className="shopswitch__role">{roleLabel(current.role, t)}</span>
            </>
          ) : (
            <span className="skeleton skeleton--line" aria-hidden="true" data-testid="shop-pending" />
          )}
        </span>
        <Icon name="chevronDown" size={16} />
      </button>
      {open ? (
        <div className="popover popover--left" role="menu" aria-label={t('shop.yourShops')}>
          {/* U6: shops first, then the creator workspace(s) under their own label. */}
          {(['SELLER', 'CREATOR'] as const).map((kind) => {
            const group = shops.filter((shop) => workspaceKind(shop) === kind);
            if (!group.length) return null;
            return (
              <div key={kind} role="group" aria-label={t(kind === 'SELLER' ? 'shop.yourShops' : 'shop.yourCreator')}>
                <div className="menu__label">{t(kind === 'SELLER' ? 'shop.yourShops' : 'shop.yourCreator')}</div>
                {group.map((shop) => {
            const selected = shop.id === me?.tenant_id;
            return (
              <button
                key={shop.id}
                type="button"
                role="menuitemradio"
                aria-checked={selected}
                className="menuitem"
                disabled={busy}
                onClick={() => void choose(shop.id)}
              >
                <span className="shopavatar shopavatar--sm" aria-hidden="true">
                  {initialOf(shop.name)}
                </span>
                <span className="menuitem__main">
                  <span className="menuitem__title">{shop.name}</span>
                  <span className="menuitem__sub">
                    {roleLabel(shop.role, t)}
                    {shop.onboarding_complete ? '' : ` · ${t('shop.setupIncomplete')}`}
                  </span>
                </span>
                {selected ? <Icon name="check" size={16} /> : null}
              </button>
            );
                })}
              </div>
            );
          })}
          {failed ? (
            <p className="formerror menu__error" role="alert">
              {t('shop.switchFailed')}
            </p>
          ) : null}
          {can('settings.manage') && workspaceKind(current ?? undefined) === 'SELLER' ? (
            <>
              <div className="menu__sep" />
              <Link href="/settings" className="menuitem" role="menuitem" onClick={close}>
                <Icon name="store" size={16} />
                <span className="menuitem__main">{t('act.shopSettings')}</span>
              </Link>
            </>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function AccountMenu({ app }: { app: AppName }) {
  const { t, locale, session, signOut } = useSession();
  const { me, current, switchShop } = useShop();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [switching, setSwitching] = useState(false);
  const persona = personaLinks(me, current);
  const router = useRouter();
  const ref = useRef<HTMLDivElement>(null);

  /** R2: "Become a creator" makes the Studio (`POST /creators`) and switches to it. */
  async function becomeCreator(displayName: string) {
    try {
      if (displayName.trim().length < 2) throw new Error('name');
      const made = await api.post<{ tenant_id: string }>('/creators', { display_name: displayName.trim() });
      await switchShop(made.tenant_id, '/studio');
    } catch {
      // The Studio page asks for a name and shows the error in the UI's language.
      router.push('/studio');
    }
  }
  const close = useCallback(() => setOpen(false), []);
  useDismiss(open, ref, close);

  const email = session?.user.email ?? null;
  const name = me?.display_name || email || t('top.account');
  const bn = locale === 'bn';

  return (
    <div className="popoverwrap" ref={ref}>
      <button
        type="button"
        className="avatarbtn"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={t('top.account')}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="avatar" aria-hidden="true">
          {initialOf(name)}
        </span>
      </button>
      {open ? (
        <div className="popover popover--right" role="menu" aria-label={t('top.account')}>
          <div className="menu__identity">
            <span className="avatar avatar--lg" aria-hidden="true">
              {initialOf(name)}
            </span>
            <span className="menuitem__main">
              <span className="menu__caption">{t('top.signedInAs')}</span>
              <span className="menuitem__title">{name}</span>
              {email && email !== name ? <span className="menuitem__sub">{email}</span> : null}
              {current ? (
                <span className="menuitem__sub">
                  {current.name} · {roleLabel(current.role, t)}
                </span>
              ) : null}
            </span>
          </div>
          {/* U10: on a phone the language toggle lives here, not in the top bar. */}
          <div className="menu__locale" data-testid="menu-locale">
            <span className="menu__caption">{t('common.language')}</span>
            <LocaleToggle />
          </div>
          <div className="menu__sep" />
          {/* WP "Two personas": one sign-in, a shop and a Creator Studio. */}
          {persona.switchTo ? (
            <button
              type="button"
              className="menuitem"
              role="menuitem"
              disabled={switching}
              data-testid="menu-persona-switch"
              onClick={() => {
                const target = persona.switchTo!;
                setSwitching(true);
                close();
                void switchShop(target.tenantId, homeHref(target.kind)).finally(() => setSwitching(false));
              }}
            >
              <Icon name={persona.switchTo.kind === 'CREATOR' ? 'user' : 'store'} size={16} />
              <span className="menuitem__main">
                {persona.switchTo.kind === 'CREATOR'
                  ? t('persona.toCreator')
                  : t('persona.toSeller', { shop: persona.switchTo.name })}
              </span>
            </button>
          ) : null}
          {persona.createCreator ? (
            <button
              type="button"
              className="menuitem"
              role="menuitem"
              disabled={switching}
              data-testid="menu-create-creator"
              onClick={() => {
                setSwitching(true);
                close();
                void becomeCreator(me?.display_name || current?.name || '').finally(() => setSwitching(false));
              }}
            >
              <Icon name="plus" size={16} />
              <span className="menuitem__main">{t('persona.createCreator')}</span>
            </button>
          ) : null}
          {persona.openShop ? (
            <Link href="/studio/open-shop" className="menuitem" role="menuitem" onClick={close} data-testid="menu-open-shop">
              <Icon name="store" size={16} />
              <span className="menuitem__main">{t('persona.openShop')}</span>
            </Link>
          ) : null}
          <Link
            href={app === 'studio' ? '/studio/settings' : app === 'network' ? '/creators/account' : '/settings'}
            className="menuitem"
            role="menuitem"
            onClick={close}
          >
            <Icon name="settings" size={16} />
            <span className="menuitem__main">{t('nav.settings')}</span>
          </Link>
          {/* Launch run 19: "Feedback pathan", sent with the page it came from. */}
          <Link
            href={`/feedback?from=${encodeURIComponent(pathname ?? '/')}`}
            className="menuitem"
            role="menuitem"
            data-testid="menu-feedback"
            onClick={close}
          >
            <Icon name="bell" size={16} />
            <span className="menuitem__main">{t('nav.feedback')}</span>
          </Link>
          <Link
            href={bn ? '/terms/bn' : '/terms'}
            className="menuitem"
            role="menuitem"
            onClick={close}
          >
            <Icon name="document" size={16} />
            <span className="menuitem__main">{t('legal.terms')}</span>
          </Link>
          <Link
            href={bn ? '/privacy-policy/bn' : '/privacy-policy'}
            className="menuitem"
            role="menuitem"
            onClick={close}
          >
            <Icon name="document" size={16} />
            <span className="menuitem__main">{t('legal.privacy')}</span>
          </Link>
          <Link
            href={bn ? '/account-deletion/bn' : '/account-deletion'}
            className="menuitem"
            role="menuitem"
            onClick={close}
          >
            <Icon name="document" size={16} />
            <span className="menuitem__main">{t('legal.deletion')}</span>
          </Link>
          <div className="menu__sep" />
          <button
            type="button"
            className="menuitem"
            role="menuitem"
            onClick={() => {
              close();
              void signOut();
            }}
          >
            <Icon name="signOut" size={16} />
            <span className="menuitem__main">{t('auth.signOut')}</span>
          </button>
        </div>
      ) : null}
    </div>
  );
}

const WS_USED_KEY = 'ecomsbd.wsUsed';

/** D2: the Network's "Workstation" button opens "Your apps" (AppSwitch.dc.html). */
function AppMenu() {
  const { t } = useSession();
  const { me, workspaceKey, switchShop } = useShop();
  // D2: a shop that never used the Workstation is invited to set it up (free).
  // U6: decided once per shop: before /me the label this browser last saw for
  // this shop (no "Workstation" → "Set up" flip after load), then /me's answer.
  const [seen] = useState(() => (workspaceKey ? readPref(`${WS_USED_KEY}.${workspaceKey}`) : null));
  const used = me ? me.workstation_used !== false : seen !== 'no';
  useEffect(() => {
    if (me?.tenant_id && me.workstation_used !== undefined) {
      writePref(`${WS_USED_KEY}.${me.tenant_id}`, me.workstation_used ? 'yes' : 'no');
    }
  }, [me?.tenant_id, me?.workstation_used]);
  const label = used ? t('shell.workstation') : t('ws.setUp');
  const studio = me?.tenants.find((tenant) => workspaceKind(tenant) === 'CREATOR') ?? null;
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useDismiss(open, ref, close);
  return (
    <div className="popoverwrap" ref={ref}>
      <button
        type="button"
        className="appbtn"
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        data-testid="app-menu"
        onClick={() => setOpen((value) => !value)}
      >
        <Icon name="apps" size={18} />
        <span className="appbtn__label">{label}</span>
      </button>
      {open ? (
        <div className="popover popover--right appmenu" role="menu" aria-label={t('shell.yourApps')}>
          <div className="menu__label">{t('shell.yourApps')}</div>
          <div className="appmenu__item appmenu__item--here" role="menuitem" aria-current="true">
            <span className="appmenu__icon appmenu__icon--network" aria-hidden="true">e</span>
            <span className="menuitem__main">
              <span className="menuitem__title">{t('shell.appNetwork')}</span>
              <span className="menuitem__sub">{t('shell.appNetworkSub')}</span>
            </span>
            <span className="appmenu__note">{t('shell.youAreHere')}</span>
          </div>
          <Link href="/dashboard" className="appmenu__item" role="menuitem" onClick={close} data-testid="open-workstation">
            <span className="appmenu__icon appmenu__icon--workstation" aria-hidden="true">W</span>
            <span className="menuitem__main">
              <span className="menuitem__title">{t('shell.workstation')}</span>
              <span className="menuitem__sub">{t('shell.appWorkstationSub')}</span>
            </span>
            <span className="appmenu__note appmenu__note--open">{t('shell.open')}</span>
          </Link>
          {studio ? (
            <button
              type="button"
              className="appmenu__item"
              role="menuitem"
              data-testid="open-studio"
              onClick={() => {
                close();
                void switchShop(studio.id, '/studio');
              }}
            >
              <span className="appmenu__icon appmenu__icon--studio" aria-hidden="true">S</span>
              <span className="menuitem__main">
                <span className="menuitem__title">{t('shell.appCreator')}</span>
                <span className="menuitem__sub">{studio.name} · {t('shell.appStudioSub')}</span>
              </span>
              <span className="appmenu__note appmenu__note--open">{t('shell.switchTo')}</span>
            </button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

/**
 * R2 F3: the bell is a popover with the latest 10 notices of this app, each opening
 * its own page in this app; mark one or all read; "See all" opens the centre in
 * the same frame. The count is live (realtime, else a poll at most every 60 s).
 */
function BellMenu({ app, unread }: { app: AppName; unread: number }) {
  const { t, locale } = useSession();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useDismiss(open, ref, close);
  const list = useApi<Page<AppNotification>>(open ? '/notifications' : null, { app, limit: 10, lang: locale });
  const reload = list.reload;
  const seen = useRef(unread);
  useEffect(() => {
    // A new notice (or one read elsewhere) while the list is open: show it.
    if (seen.current === unread) return;
    seen.current = unread;
    if (open) reload();
  }, [open, unread, reload]);

  const changed = () => window.dispatchEvent(new Event(NOTIFICATIONS_CHANGED));
  async function markRead(notification: AppNotification) {
    if (notification.read_at) return;
    try {
      await api.post(`/notifications/${notification.id}/read`, undefined, { lang: locale });
    } finally {
      changed();
    }
  }
  async function markAll() {
    try {
      await api.post('/notifications/read-all', undefined, { app });
    } finally {
      changed();
    }
  }
  function openOne(notification: AppNotification) {
    const href = hrefFor(notification, app);
    void markRead(notification);
    if (href) {
      close();
      router.push(href);
    }
  }

  const items = list.data?.items ?? [];
  return (
    <div className="popoverwrap" ref={ref}>
      <button
        type="button"
        className="iconbtn"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={unread > 0 ? t('top.unread', { count: unread }) : t('nav.notifications')}
        title={t('nav.notifications')}
        onClick={() => setOpen((value) => !value)}
        data-testid="bell"
      >
        <Icon name="bell" />
        {unread > 0 ? (
          <span className="iconbtn__badge" aria-hidden="true" data-testid="bell-count">
            {unread > 99 ? '99+' : unread}
          </span>
        ) : null}
      </button>
      {open ? (
        <div className="popover popover--right bell" role="dialog" aria-label={t('bell.title')} data-testid="bell-popover">
          <div className="bell__head">
            <span className="menuitem__title">{t('bell.title')}</span>
            {unread > 0 ? (
              <button type="button" className="btn btn--sm btn--ghost" onClick={() => void markAll()} data-testid="bell-mark-all">
                {t('bell.markAll')}
              </button>
            ) : null}
          </div>
          <div className="bell__list">
            {list.loading && !list.data ? <p className="palette__note">{t('pal.searching')}</p> : null}
            {list.error ? <p className="palette__note">{t('bell.failed')}</p> : null}
            {list.data && items.length === 0 ? <p className="palette__note">{t('bell.empty')}</p> : null}
            {items.map((notification) => {
              const href = hrefFor(notification, app);
              const unseen = !notification.read_at;
              return (
                <div key={notification.id} className="bell__item" data-unread={unseen} data-testid="bell-item">
                  <button
                    type="button"
                    className="bell__open"
                    onClick={() => openOne(notification)}
                    disabled={!href && !unseen}
                  >
                    <span className="menuitem__title">{notification.title}</span>
                    <span className="menuitem__sub">{notification.body}</span>
                    <span className="menuitem__sub">
                      {new Date(notification.created_at).toLocaleString(locale === 'bn' ? 'bn-BD' : 'en-GB', {
                        day: 'numeric',
                        month: 'short',
                        hour: '2-digit',
                        minute: '2-digit',
                      })}
                    </span>
                  </button>
                  {unseen ? (
                    <button
                      type="button"
                      className="iconbtn bell__mark"
                      onClick={() => void markRead(notification)}
                      aria-label={t('bell.markRead')}
                      title={t('bell.markRead')}
                    >
                      <Icon name="check" size={14} />
                    </button>
                  ) : null}
                </div>
              );
            })}
          </div>
          <Link href="/notifications" className="menuitem bell__all" onClick={close} data-testid="bell-see-all">
            <span className="menuitem__main">{t('bell.seeAll')}</span>
            <Icon name="arrowRight" size={14} />
          </Link>
        </div>
      ) : null}
    </div>
  );
}

function Topbar({
  app,
  narrow,
  unread,
  onOpenNav,
  onOpenPalette,
}: {
  app: AppName;
  narrow: boolean;
  unread: number;
  onOpenNav: () => void;
  onOpenPalette: () => void;
}) {
  const { t } = useSession();
  const { me } = useShop();
  const studio = app === 'studio';
  // One workspace has nothing to switch: the Studio's bar starts with the search box then.
  const alone = studio && me !== null && me.tenants.length < 2;
  return (
    <header className="topbar">
      {narrow ? (
        <button
          type="button"
          className="iconbtn"
          onClick={onOpenNav}
          aria-label={t('nav.open')}
          aria-controls="app-drawer"
          data-testid="drawer-open"
        >
          <Icon name="menu" />
        </button>
      ) : null}
      {app === 'workstation' ? (
        <Link href="/home" className="backbtn" data-testid="back-to-network">
          {t('shell.backToNetwork')}
        </Link>
      ) : null}
      {alone ? null : <ShopSwitcher />}
      <button
        type="button"
        className="searchtrigger"
        onClick={onOpenPalette}
        aria-label={t('pal.label')}
        aria-keyshortcuts="/ Control+K Meta+K"
      >
        <Icon name="search" size={16} />
        <span className="searchtrigger__text">{t(SEARCH_KEY[app])}</span>
        <kbd>/</kbd>
      </button>
      <div className="topbar__tools">
        {studio && !narrow && me?.market_escrow ? <BalanceChip /> : null}
        {/* The bottom bar has no Messages, so on a phone they are up here. */}
        {studio && narrow ? (
          <Link href="/studio/inbox" className="iconbtn" aria-label={t('nav.messages')} data-testid="top-messages">
            <Icon name="messaging" />
          </Link>
        ) : null}
        <BellMenu app={app} unread={unread} />
        {app === 'network' ? <AppMenu /> : null}
        <span className="topbar__locale">
          <LocaleToggle />
        </span>
        <AccountMenu app={app} />
      </div>
    </header>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
}) {
  const { t } = useSession();
  // Q-7: a page that is not on the menu says where it belongs and takes you there,
  // and a Studio section keeps its other screens in sight.
  const pathname = usePathname();
  const parent = parentOf(pathname);
  const section = sectionTabsOf(pathname);
  return (
    <>
    <header className="header">
      <div className="header__text">
        {parent ? (
          <Link className="header__back" href={parent.href} aria-label={t('nav.backTo', { page: t(parent.label) })} data-testid="page-back">
            <span aria-hidden="true">←</span> {t(parent.label)}
          </Link>
        ) : null}
        <h1 className="header__title">{title}</h1>
        {subtitle ? <p className="header__subtitle">{subtitle}</p> : null}
      </div>
      {actions ? <div className="header__actions">{actions}</div> : null}
    </header>
    {section ? <SectionTabs section={section} pathname={pathname} /> : null}
    </>
  );
}

/**
 * S2: below 900 px the Seller app gets five bottom tabs; "More" opens the full drawer.
 * The Studio has its own five below 768 px (Profile instead of "More"; ☰ in the top bar
 * opens the drawer). The Workstation keeps its drawer only.
 */
const BOTTOM_TABS: Record<'network' | 'studio', { href: string; labelKey: StringKey; icon: IconName }[]> = {
  network: [
    { href: '/home', labelKey: 'nav.home', icon: 'dashboard' },
    { href: '/creators/explore', labelKey: 'nav.creators', icon: 'search' },
    { href: '/creators/deals', labelKey: 'nav.creatorDeals', icon: 'document' },
    { href: '/creators/inbox', labelKey: 'nav.messages', icon: 'inbox' },
  ],
  studio: [
    { href: '/studio', labelKey: 'nav.home', icon: 'home' },
    { href: '/studio/opportunities', labelKey: 'nav.opportunities', icon: 'compass' },
    { href: '/studio/work', labelKey: 'nav.myWork', icon: 'briefcase' },
    { href: '/studio/earnings', labelKey: 'nav.earnings', icon: 'wallet' },
    { href: '/studio/profile', labelKey: 'nav.profile', icon: 'user' },
  ],
};

function BottomTabs({ app, onMore }: { app: 'network' | 'studio'; onMore: () => void }) {
  const { t } = useSession();
  const pathname = usePathname();
  const tabs = BOTTOM_TABS[app];
  // Q-7: matched against the whole menu: Profile is not a tab, and "/studio" (Home) is
  // where every Studio path starts, so Home lit up on Profile, Messages and Brands.
  const active = activeHref(navPath(pathname), navFor(app).flatMap((group) => group.items.map((item) => item.href)));
  return (
    <nav className="bottomtabs" aria-label={t('nav.tabs')} data-testid="bottom-tabs">
      {tabs.map((tab) => (
        <Link
          key={tab.href}
          href={tab.href}
          className="bottomtabs__tab"
          aria-current={tab.href === active ? 'page' : undefined}
        >
          <Icon name={tab.icon} size={20} />
          <span>{t(tab.labelKey)}</span>
        </Link>
      ))}
      {app === 'network' ? (
        <button type="button" className="bottomtabs__tab" onClick={onMore} aria-controls="app-drawer" data-testid="bottom-more">
          <Icon name="menu" size={20} />
          <span>{t('nav.more')}</span>
        </button>
      ) : null}
    </nav>
  );
}

/** U5: the search box and the browser tab speak for the app they are in. */
const SEARCH_KEY = { network: 'top.search.network', studio: 'top.search.studio', workstation: 'top.search' } as const;
const TAB_TITLE = { network: 'shell.tab.network', studio: 'shell.tab.studio', workstation: 'shell.tab.workstation' } as const;

/** The frame of one app. `remember` records the app for the shared pages (team, plans …). */

export function AppShell({ app, remember = true, children }: { app: AppName; remember?: boolean; children: ReactNode }) {
  const pathname = usePathname();
  const { t } = useSession();
  const persona = app === 'studio' ? 'creator' : 'seller';
  useEffect(() => {
    if (!remember) return;
    try {
      window.sessionStorage.setItem(APP_KEY, app);
    } catch {}
  }, [app, remember]);
  // U5: the browser tab names the app you are in (never "Seller workstation").
  // Next applies the route's metadata <title> after this effect on a full load,
  // so the title is set again whenever the head changes it.
  // S1: "<Page> · ecomsbd Seller" (Creator, Workstation); the page is the active nav entry.
  const tabPage = useMemo(() => {
    const items = navFor(app).flatMap((group) => group.items);
    const active = activeHref(navPath(pathname), items.map((item) => item.href));
    return items.find((item) => item.href === active)?.labelKey ?? null;
  }, [app, pathname]);
  useEffect(() => {
    const appTitle = t(TAB_TITLE[app]);
    const want = tabPage ? `${t(tabPage)} · ${appTitle}` : appTitle;
    const apply = () => {
      if (document.title !== want) document.title = want;
    };
    apply();
    const observer = new MutationObserver(apply);
    observer.observe(document.head, { subtree: true, childList: true, characterData: true });
    return () => observer.disconnect();
  }, [app, tabPage, t]);
  // Counted once here and shown in both the sidebar and the top bar.
  const unread = useUnreadCount(pathname, app);
  const [collapsedPref, setCollapsedPref] = usePersistedFlag(COLLAPSED_KEY);
  // The Studio folds to its icons under 1024 px and is a phone under 768 px; the other apps
  // keep 1200 and 900 (globals.css has the same numbers).
  const medium = useMediaQuery(app === 'studio' ? '(max-width: 1023px)' : '(max-width: 1199px)');
  const narrow = useMediaQuery(app === 'studio' ? '(max-width: 767px)' : '(max-width: 899px)');
  // S2: the drawer remembers the page it was opened on, so a route change closes it.
  const [navOpenAt, setNavOpenAt] = useState<string | null>(null);
  const navOpen = navOpenAt !== null && navOpenAt === pathname;
  const setNavOpen = useCallback((open: boolean) => setNavOpenAt(open ? pathname : null), [pathname]);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const collapsed = !narrow && (medium || collapsedPref);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.key === 'k' || event.key === 'K') && (event.metaKey || event.ctrlKey)) {
        event.preventDefault();
        setPaletteOpen(true);
      } else if (
        event.key === '/' &&
        !event.metaKey &&
        !event.ctrlKey &&
        !event.altKey &&
        !isEditable(event.target)
      ) {
        event.preventDefault();
        setPaletteOpen(true);
      } else if (event.key === 'Escape') {
        setNavOpenAt(null);
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, []);

  const closeNav = useCallback(() => setNavOpenAt(null), []);
  const closePalette = useCallback(() => setPaletteOpen(false), []);
  const drawerOpen = narrow && navOpen;
  // S2: the page is locked only while the drawer is visible; focus goes back to ☰.
  useEffect(() => {
    if (!drawerOpen) return;
    const html = document.documentElement;
    const before = html.style.overflow;
    html.style.overflow = 'hidden';
    return () => {
      html.style.overflow = before;
      document.querySelector<HTMLElement>('[data-testid="drawer-open"]')?.focus();
    };
  }, [drawerOpen]);

  return (
    <ShellAppContext.Provider value={app}>
    <div className="shell" data-collapsed={collapsed} data-navopen={narrow && navOpen} data-persona={persona} data-app={app}>
      <a className="skiplink" href="#main">
        {t('nav.skip')}
      </a>
      <Sidebar
        app={app}
        collapsed={collapsed}
        canCollapse={!medium}
        onToggleCollapsed={() => setCollapsedPref(!collapsedPref)}
        onNavigate={closeNav}
        unread={unread}
        drawer={narrow ? (navOpen ? 'open' : 'closed') : undefined}
      />
      {narrow && navOpen ? (
        <div className="shell__scrim" role="presentation" onClick={closeNav} />
      ) : null}
      <div className="main">
        <Topbar
          app={app}
          narrow={narrow}
          unread={unread}
          onOpenNav={() => setNavOpen(true)}
          onOpenPalette={() => setPaletteOpen(true)}
        />
        <main id="main" className="workspace" tabIndex={-1}>
          {children}
        </main>
      </div>
      {narrow && app !== 'workstation' ? <BottomTabs app={app} onMore={() => setNavOpen(true)} /> : null}
      {paletteOpen ? <CommandPalette app={app} onClose={closePalette} /> : null}
    </div>
    </ShellAppContext.Provider>
  );
}

/**
 * Hard rule 3: before `/me` answers and when this browser has not confirmed the
 * workspace's kind, the frame has no nav items, no shop name and no brand words.
 */
export function ShellSkeleton() {
  const { t } = useSession();
  return (
    <div className="shell shell--pending" data-testid="shell-skeleton">
      <aside className="sidebar" aria-hidden="true" />
      <div className="main">
        <header className="topbar" aria-hidden="true" />
        <main id="main" className="workspace" tabIndex={-1}>
          <LogoLoader label={t('common.loading')} screen />
        </main>
      </div>
    </div>
  );
}

/** The app a member was in, for the shared pages: never the seller's apps for a Studio. */
export function sharedApp(kind: 'SELLER' | 'CREATOR'): AppName {
  if (kind === 'CREATOR') return 'studio';
  let stored: string | null = null;
  try {
    stored = window.sessionStorage.getItem(APP_KEY);
  } catch {}
  return stored === 'workstation' ? 'workstation' : 'network';
}
