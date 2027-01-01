import { readPref } from './prefs.ts';

/** `GET /v1/me`: the signed-in member, their shops, and the active one. */

/** V5 workspace kind (ADR 0006). Absent on an older API, which only has shops. */
export type WorkspaceKind = 'SELLER' | 'CREATOR';

export interface ShopSummary {
  id: string;
  name: string;
  role: string;
  onboarding_complete: boolean;
  kind?: WorkspaceKind;
  /** WP-S5, retired by D3 (no modes): still sent for old app builds; the web never reads it. */
  workspace_mode?: string;
  /** WP "Two personas": where the workspace is in support's network review. */
  network_status?: NetworkStatus;
  /** A test workspace: no real shop or creator sees it (absent from an older API). */
  is_test?: boolean;
}

/** WP "Two personas": per-workspace network access (browse first, act once APPROVED). */
export type NetworkStatus = 'NONE' | 'REQUESTED' | 'APPROVED' | 'DECLINED';

/** The active shop of a `/me` answer. */
export function shownShop(me: Me | null): ShopSummary | null {
  return me?.tenants.find((shop) => shop.id === me.tenant_id) ?? null;
}

/**
 * The kind of the workspace `/me` last confirmed in this browser, so a shell can
 * draw the right frame before `/me` answers again. Only the kind, nothing else.
 */
export const KIND_KEY = 'ecomsbd.kind';

/** Holds the id of this person's finished shop or Studio, once this browser has opened it. */
export const readyKey = (userId: string) => `ecomsbd.readyShop.${userId}`;

export function rememberedKind(): WorkspaceKind | null {
  const kind = readPref(KIND_KEY);
  return kind === 'SELLER' || kind === 'CREATOR' ? kind : null;
}

/** The kind of a workspace from `/v1/me`; an older API means a shop. */
export function workspaceKind(shop: ShopSummary | undefined): WorkspaceKind {
  return shop?.kind === 'CREATOR' ? 'CREATOR' : 'SELLER';
}

export interface Me {
  user_id: string;
  display_name: string | null;
  masked_phone: string | null;
  locale: string;
  tenant_id: string | null;
  role: string | null;
  permissions: string[];
  tenants: ShopSummary[];
  needs_onboarding: boolean;
  /** `GET /v1/autopilot` answers for the active shop (absent on an older API). */
  autopilot_available?: boolean;
  /** P2 #6: `voice_confirmation_enabled` is on, so `/voice/intro` answers. */
  voice_available?: boolean;
  /** V5: `market_enabled` is on for the active workspace (absent on an older API). */
  market_available?: boolean;
  /** V5 `MARKET_SELLER_TAB` (the phone's tab bar; the web always lists Creators). */
  market_seller_tab?: 'TAB' | 'MORE';
  /** V5 WP-M1.1: creator sign-up (`POST /v1/creators`) is open. */
  market_creator_signup?: boolean;
  /** V6: `hire_enabled` is on for the active workspace (absent on an older API). */
  hire_available?: boolean;
  /** WP-S4: the role picked at sign-up, and the workspace this user last chose. */
  signup_intent?: 'SELLER' | 'CREATOR' | null;
  last_tenant_id?: string | null;
  /** WP "Two personas": the active workspace's network status. */
  network_status?: NetworkStatus;
  /** Browsing creators and brands is open (the global kill switch is not set). */
  network_browse?: boolean;
  /** Network-first D7: one state per network feature (see `lib/features.ts`). */
  network_features?: Record<string, string>;
  /** The hires list answers: paid hires are open here, or the workspace already has one. */
  hires_open?: boolean;
  /** Creators' money is held by ecomsbd: the Studio's top bar shows the balance. */
  market_escrow?: boolean;
  /** D2: the shop has used the Workstation (an own order, a courier account or a product). */
  workstation_used?: boolean;
}

/**
 * Whether the workspace can open: a shop is selected and its setup is done.
 *
 * `needs_onboarding` alone is not enough — the API also sets it for a member of
 * several shops whose session has none selected yet, who needs a picker, not a
 * setup form. And a member who cannot edit the shop works in it as it is
 * rather than being stopped at a form they could not save.
 */
export function workspaceReady(me: Me): boolean {
  if (me.tenant_id === null) {
    return false;
  }
  const current = me.tenants.find((shop) => shop.id === me.tenant_id);
  return !current || current.onboarding_complete || !me.permissions.includes('settings.manage');
}

/**
 * WP-S4: the header's persona switch, for someone with a shop and a creator
 * Studio. Seller opens the current shop if one is open, else the shop used
 * last, else the first; null when the user has only one kind of workspace.
 */
export function personaOptions(me: Me | null): { kind: WorkspaceKind; tenantId: string }[] | null {
  if (!me) return null;
  const shops = me.tenants.filter((shop) => workspaceKind(shop) === 'SELLER');
  const studio = me.tenants.find((shop) => workspaceKind(shop) === 'CREATOR');
  if (!shops.length || !studio) return null;
  const pick =
    shops.find((shop) => shop.id === me.tenant_id) ??
    shops.find((shop) => shop.id === me.last_tenant_id) ??
    shops[0]!;
  return [
    { kind: 'SELLER', tenantId: pick.id },
    { kind: 'CREATOR', tenantId: studio.id },
  ];
}
