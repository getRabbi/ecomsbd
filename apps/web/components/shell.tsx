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
import { PhoneTables } from '@/components/PhoneTables';
import { initialOf, roleLabel } from '@/components/ShopSetup';
import { BrandMark, LocaleToggle } from '@/components/ui';
import { api, type Page } from '@/lib/api';
import type { StringKey } from '@/lib/i18n';
import { workspaceKind } from '@/lib/me';
import { activeHref, homeHref, isTool, navFor, visibleNav, type AppName } from '@/lib/nav';
import { inDigits } from '@/lib/digits';
import { hrefFor, NOTIFICATIONS_CHANGED, useUnreadCount, type AppNotification } from '@/lib/notifications';
import { navPath, personaLinks } from '@/lib/personas';
import { parentOf, sectionTabsOf } from '@/lib/section-nav';
import { useNavCounts, type NavCounts } from '@/lib/seller-counts';
import { readPref, useMediaQuery, usePersistedFlag, writePref } from '@/lib/prefs';
import { useSession } from '@/lib/session';
import { ShopWords } from '@/lib/shop-words';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

/**
 * The desktop frame: a persistent navy sidebar, a global top bar, and a content
 * area that owns its own scrolling.
 *
 * The sidebar is grouped the way a shop is staffed — the daily desk, the money
 * desk, growth, running the shop — so a role that cannot see Money loses a
 * labelled section rather than leaving a hole in a list. The seller's app and the
 * Studio fold it to an icon rail below 1024 px and are phones below 768 px (the seller's
 * then has no side menu at all: a bottom bar and the shop's menu in the header); the
 * Workstation folds below 1200 px and has a drawer below 900 px.
 *
 * The top bar carries what applies on every screen: which shop this is, search
 * and quick actions, notifications, language and the account.
 *
 * Network-first (D2, D4, D5): one frame, three apps. The Network (`/home`,
 * `/creators/*`) is the seller's first screen; the Workstation (`/dashboard`,
 * `/orders` …) is its own app behind the last button of the menu, with "← Seller" to come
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

/** Seller final (M1): on a phone the bar on top says which page this is; the page tells it. */
const PageTitleContext = createContext<(title: string | null) => void>(() => undefined);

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
  counts,
  drawer,
}: {
  app: AppName;
  counts: NavCounts;
  collapsed: boolean;
  canCollapse: boolean;
  /** S2: on a phone the sidebar is a drawer: open, closed (inert) or not a drawer. */
  drawer?: 'open' | 'closed';
  onToggleCollapsed: () => void;
  onNavigate: () => void;
  unread: number;
}) {
  const pathname = usePathname();
  const { t, locale } = useSession();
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
            {group.bare ? null : <div className="sidebar__grouplabel">{t(group.labelKey)}</div>}
            {group.items.map((item) => {
              const active = activeHref(path, all.flatMap((entry) => entry.items.map((link) => link.href))) === item.href;
              const label = t(item.labelKey);
              const waits = item.count ? counts[item.count] : 0;
              const badge = item.href === '/notifications' ? unread : waits;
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
                  {badge > 0 ? (
                    <span className="navlink__badge" aria-label={t(item.count ? 'nav.waits' : 'top.unread', { count: badge })}>
                      {inDigits(badge > 99 ? '99+' : badge, locale)}
                    </span>
                  ) : null}
                </Link>
              );
            })}
          </div>
        ))}
        {app === 'network' ? <WorkstationLink collapsed={collapsed} onNavigate={onNavigate} /> : null}
        {app === 'workstation' ? (
          <Link href="/home" className="navlink navlink--back" title={collapsed ? t('shell.backToNetwork') : undefined} onClick={onNavigate} data-testid="back-to-network">
            <Icon name="back" />
            <span className="navlink__label">{t('shell.backToNetwork')}</span>
          </Link>
        ) : null}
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

/** This person's shops, then the creator workspace(s) under their own label (U6). */
function ShopList({ close }: { close: () => void }) {
  const { t } = useSession();
  const { me, switchShop } = useShop();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const shops = me?.tenants ?? [];

  async function choose(id: string) {
    if (id === me?.tenant_id) {
      close();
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
    <>
      {(['SELLER', 'CREATOR'] as const).map((kind) => {
        const group = shops.filter((shop) => workspaceKind(shop) === kind);
        if (!group.length) return null;
        return (
          <div key={kind} role="group" aria-label={t(kind === 'SELLER' ? 'shop.yourShops' : 'shop.yourCreator')}>
            <div className="menu__label">{t(kind === 'SELLER' ? 'shop.yourShops' : 'shop.yourCreator')}</div>
            {group.map((shop) => {
              const selected = shop.id === me?.tenant_id;
              return (
                <button key={shop.id} type="button" role="menuitemradio" aria-checked={selected} className="menuitem" disabled={busy} onClick={() => void choose(shop.id)}>
                  <span className="shopavatar shopavatar--sm" aria-hidden="true">
                    {initialOf(shop.name)}
                  </span>
                  <span className="menuitem__main">
                    <span className="menuitem__title">{shop.name}</span>
                    <span className="menuitem__sub">
                      {roleLabel(shop.role, t)}
                      {shop.is_test ? ` · ${t('shop.test')}` : ''}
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
    </>
  );
}

function ShopSwitcher() {
  const { t } = useSession();
  const { current } = useShop();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useDismiss(open, ref, close);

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
              <span className="shopswitch__role" data-testid={current.is_test ? 'test-workspace' : undefined}>
                {current.is_test ? t('shop.test') : roleLabel(current.role, t)}
              </span>
            </>
          ) : (
            <span className="skeleton skeleton--line" aria-hidden="true" data-testid="shop-pending" />
          )}
        </span>
        <Icon name="chevronDown" size={16} />
      </button>
      {open ? (
        <div className="popover popover--left" role="menu" aria-label={t('shop.yourShops')}>
          <ShopList close={close} />
        </div>
      ) : null}
    </div>
  );
}

/**
 * The person's menu. In the seller's app and the Workstation it is the shop's: its letter and name open the shop
 * page, Settings, the other shops and everything the avatar holds elsewhere (one menu, and on
 * a phone the only one).
 */
function AccountMenu({ app, narrow }: { app: AppName; narrow: boolean }) {
  const { t, locale, session, signOut } = useSession();
  const { me, current, switchShop } = useShop();
  const seller = app !== 'studio';
  const workstation = useWorkstationLabel();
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
        className={seller ? 'shopbtn' : 'avatarbtn'}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={seller && current ? t('top.shopMenu', { shop: current.name }) : t('top.account')}
        onClick={() => setOpen((value) => !value)}
        data-testid={seller ? 'shop-menu' : undefined}
      >
        <span className={seller ? 'shopavatar' : 'avatar'} aria-hidden="true">
          {seller ? (current ? initialOf(current.name) : '') : initialOf(name)}
        </span>
        {seller && !narrow ? (
          <span className="shopbtn__name">{current?.name ?? <span className="skeleton skeleton--line" aria-hidden="true" data-testid="shop-pending" />}</span>
        ) : null}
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
              {current?.is_test ? <span className="menu__caption">{t('shop.testHint')}</span> : null}
            </span>
          </div>
          {/* U10: on a phone the language toggle lives here, not in the top bar. */}
          <div className="menu__locale" data-testid="menu-locale">
            <span className="menu__caption">{t('common.language')}</span>
            <LocaleToggle />
          </div>
          <div className="menu__sep" />
          {seller ? (
            <>
              <Link href="/creators/shop-profile" className="menuitem" role="menuitem" onClick={close} data-testid="menu-shop-page">
                <Icon name="store" size={16} />
                <span className="menuitem__main">{t('nav.shopPage')}</span>
              </Link>
              <Link href="/creators/account" className="menuitem" role="menuitem" onClick={close}>
                <Icon name="settings" size={16} />
                <span className="menuitem__main">{t('nav.settings')}</span>
              </Link>
              {narrow ? (
                <>
                  <Link href="/analytics" className="menuitem" role="menuitem" onClick={close}>
                    <Icon name="insights" size={16} />
                    <span className="menuitem__main">{t('an.title')}</span>
                  </Link>
                  <Link href={app === 'network' ? '/dashboard' : '/home'} className="menuitem" role="menuitem" onClick={close} data-testid="menu-workstation">
                    <Icon name={app === 'network' ? 'apps' : 'back'} size={16} />
                    <span className="menuitem__main">{app === 'network' ? workstation : t('shell.backToNetwork')}</span>
                  </Link>
                </>
              ) : null}
              <div className="menu__sep" />
              {(me?.tenants.length ?? 0) > 1 ? (
                <>
                  <ShopList close={close} />
                  <div className="menu__sep" />
                </>
              ) : null}
            </>
          ) : null}
          {/* WP "Two personas": one sign-in, a shop and a Creator Studio. */}
          {persona.switchTo && !seller ? (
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
          {seller ? null : (
            <Link href="/studio/settings" className="menuitem" role="menuitem" onClick={close}>
              <Icon name="settings" size={16} />
              <span className="menuitem__main">{t('nav.settings')}</span>
            </Link>
          )}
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

/** The other app's door, last in the seller's menu (SellerNav.dc.html). */
function useWorkstationLabel(): string {
  const { t } = useSession();
  const { me, workspaceKey } = useShop();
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
  return t(used ? 'shell.workstation' : 'ws.setUp');
}

function WorkstationLink({ collapsed, onNavigate }: { collapsed: boolean; onNavigate: () => void }) {
  const label = useWorkstationLabel();
  return (
    <Link href="/dashboard" className="navlink navlink--workstation" title={collapsed ? label : undefined} aria-label={label} onClick={onNavigate} data-testid="open-workstation">
      <Icon name="apps" />
      <span className="navlink__label">{label}</span>
    </Link>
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
            {inDigits(unread > 99 ? '99+' : unread, locale)}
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

/** Where a page that is not on the menu belongs, else the app's mark (the phone's header). */
function PhoneTitle({ title, mark }: { title: string; mark: boolean }) {
  const { t } = useSession();
  const parent = parentOf(usePathname());
  return (
    <>
      {parent ? (
        <Link href={parent.href} className="iconbtn phonebar__back" aria-label={t('nav.backTo', { page: t(parent.label) })} data-testid="phone-back">
          <Icon name="back" size={22} />
        </Link>
      ) : mark ? (
        <Link href="/home" className="phonebar__mark" aria-label={t('app.name')}>
          <BrandMark size={30} />
        </Link>
      ) : null}
      {/* The page's own heading says it to a screen reader. */}
      <span className="phonebar__title" aria-hidden="true" data-testid="phone-title">
        {title}
      </span>
    </>
  );
}

function Topbar({
  app,
  narrow,
  unread,
  messages,
  title,
  onOpenNav,
  onOpenPalette,
}: {
  app: AppName;
  narrow: boolean;
  unread: number;
  /** Chats with something new, and the page's name: the seller's phone header shows both. */
  messages: number;
  title: string;
  onOpenNav: () => void;
  onOpenPalette: () => void;
}) {
  const { t, locale } = useSession();
  const { me } = useShop();
  const studio = app === 'studio';
  const seller = !studio;
  if (seller && narrow) {
    return (
      <header className="topbar phonebar">
        {app === 'workstation' ? (
          <button type="button" className="iconbtn" onClick={onOpenNav} aria-label={t('nav.open')} aria-controls="app-drawer" data-testid="drawer-open">
            <Icon name="menu" />
          </button>
        ) : null}
        <PhoneTitle title={title} mark={app === 'network'} />
        <div className="topbar__tools">
          <BellMenu app={app} unread={unread} />
          {app === 'network' ? (
            <Link href="/creators/inbox" className="iconbtn" aria-label={messages > 0 ? `${t('nav.messages')}, ${t('nav.waits', { count: messages })}` : t('nav.messages')} data-testid="top-messages">
              <Icon name="messaging" />
              {messages > 0 ? (
                <span className="iconbtn__badge" aria-hidden="true">
                  {inDigits(messages > 99 ? '99+' : messages, locale)}
                </span>
              ) : null}
            </Link>
          ) : (
            <button type="button" className="iconbtn" onClick={onOpenPalette} aria-label={t('pal.label')}>
              <Icon name="search" />
            </button>
          )}
          <AccountMenu app={app} narrow />
        </div>
      </header>
    );
  }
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
      {alone || seller ? null : <ShopSwitcher />}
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
        {seller ? null : <BellMenu app={app} unread={unread} />}
        <span className="topbar__locale">
          <LocaleToggle />
        </span>
        {seller ? <BellMenu app={app} unread={unread} /> : null}
        <AccountMenu app={app} narrow={narrow} />
      </div>
    </header>
  );
}

export function PageHeader({
  title,
  short,
  subtitle,
  actions,
}: {
  title: string;
  /** The title in the phone's bar, where a greeting does not fit. */
  short?: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
}) {
  const { t } = useSession();
  // Q-7: a page that is not on the menu says where it belongs and takes you there,
  // and a Studio section keeps its other screens in sight.
  const pathname = usePathname();
  const parent = parentOf(pathname);
  const section = sectionTabsOf(pathname);
  const tell = useContext(PageTitleContext);
  useEffect(() => {
    tell(short ?? title);
    return () => tell(null);
  }, [tell, title, short]);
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
 * Below 768 px the seller's app and the Studio have five bottom tabs. The seller's (M1) has
 * no drawer: messages and the shop's menu are in the header. In the Studio ☰ in the top bar
 * opens the drawer. The Workstation keeps its drawer only.
 */
const BOTTOM_TABS: Record<'network' | 'studio', { href: string; labelKey: StringKey; icon: IconName; count?: keyof NavCounts }[]> = {
  network: [
    { href: '/home', labelKey: 'nav.home', icon: 'home' },
    { href: '/creators/explore', labelKey: 'nav.creators', icon: 'search' },
    { href: '/creators/work', labelKey: 'nav.work', icon: 'briefcase', count: 'work' },
    { href: '/creators/orders', labelKey: 'nav.orders', icon: 'products' },
    { href: '/creators/money', labelKey: 'nav.payments', icon: 'wallet', count: 'payments' },
  ],
  studio: [
    { href: '/studio', labelKey: 'nav.home', icon: 'home' },
    { href: '/studio/opportunities', labelKey: 'nav.opportunities', icon: 'compass' },
    { href: '/studio/work', labelKey: 'nav.work', icon: 'briefcase' },
    { href: '/studio/earnings', labelKey: 'nav.earnings', icon: 'wallet' },
    { href: '/studio/profile', labelKey: 'nav.profile', icon: 'user' },
  ],
};

function BottomTabs({ app, counts }: { app: 'network' | 'studio'; counts: NavCounts }) {
  const { t, locale } = useSession();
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
          <Icon name={tab.icon} size={app === 'network' ? 22 : 20} />
          <span>{t(tab.labelKey)}</span>
          {tab.count && counts[tab.count] > 0 ? (
            <b className="bottomtabs__count" aria-label={t('nav.waits', { count: counts[tab.count] })}>
              {inDigits(counts[tab.count] > 99 ? '99+' : counts[tab.count], locale)}
            </b>
          ) : null}
        </Link>
      ))}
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
  const counts = useNavCounts(app);
  const [pageTitle, setPageTitle] = useState<string | null>(null);
  const [collapsedPref, setCollapsedPref] = usePersistedFlag(COLLAPSED_KEY);
  // Icons only under 1024 px, a phone under 768 px (globals.css has the same numbers).
  const medium = useMediaQuery('(max-width: 1023px)');
  const narrow = useMediaQuery('(max-width: 767px)');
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
    <PageTitleContext.Provider value={setPageTitle}>
    <ShopWords on={persona === 'seller'}>
    <div className="shell" data-collapsed={collapsed} data-navopen={narrow && navOpen} data-persona={persona} data-app={app}>
      {persona === 'seller' ? <PhoneTables /> : null}
      <a className="skiplink" href="#main">
        {t('nav.skip')}
      </a>
      {narrow && app === 'network' ? null : (
        <Sidebar
          app={app}
          collapsed={collapsed}
          canCollapse={!medium}
          onToggleCollapsed={() => setCollapsedPref(!collapsedPref)}
          onNavigate={closeNav}
          unread={unread}
          counts={counts}
          drawer={narrow ? (navOpen ? 'open' : 'closed') : undefined}
        />
      )}
      {narrow && navOpen ? (
        <div className="shell__scrim" role="presentation" onClick={closeNav} />
      ) : null}
      <div className="main">
        <Topbar
          app={app}
          narrow={narrow}
          unread={unread}
          messages={counts.messages}
          title={pageTitle ?? (tabPage ? t(tabPage) : '')}
          onOpenNav={() => setNavOpen(true)}
          onOpenPalette={() => setPaletteOpen(true)}
        />
        <main id="main" className="workspace" tabIndex={-1}>
          {children}
        </main>
      </div>
      {narrow && app !== 'workstation' ? <BottomTabs app={app} counts={counts} /> : null}
      {paletteOpen ? <CommandPalette app={app} onClose={closePalette} /> : null}
    </div>
    </ShopWords>
    </PageTitleContext.Provider>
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
