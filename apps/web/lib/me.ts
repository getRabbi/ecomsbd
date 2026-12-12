/** `GET /v1/me`: the signed-in member, their shops, and the active one. */

/** V5 workspace kind (ADR 0006). Absent on an older API, which only has shops. */
export type WorkspaceKind = 'SELLER' | 'CREATOR';

export interface ShopSummary {
  id: string;
  name: string;
  role: string;
  onboarding_complete: boolean;
  kind?: WorkspaceKind;
  /** WP-S5: which navigation a shop shows (absent on an older API: the whole dashboard). */
  workspace_mode?: WorkspaceMode;
  /** WP "Two personas": where the workspace is in support's network review. */
  network_status?: NetworkStatus;
}

/** WP "Two personas": per-workspace network access (browse first, act once APPROVED). */
export type NetworkStatus = 'NONE' | 'REQUESTED' | 'APPROVED' | 'DECLINED';

/** WP-S5: NETWORK_SIMPLE shows the creator network alone; FULL the business dashboard. */
export type WorkspaceMode = 'NETWORK_SIMPLE' | 'FULL';

/** A shop's mode; an older API, or a Studio, means the whole dashboard. */
export function workspaceMode(shop: ShopSummary | undefined): WorkspaceMode {
  return shop?.kind !== 'CREATOR' && shop?.workspace_mode === 'NETWORK_SIMPLE' ? 'NETWORK_SIMPLE' : 'FULL';
}

/** A mode the API confirmed (`PATCH /v1/workspace/mode`) for one answer of `/me`. */
export interface NotedMode {
  base: Me;
  tenantId: string;
  mode: WorkspaceMode;
}

/**
 * The active shop as screens should see it. A mode the API has just confirmed
 * shows at once, until `/me` answers again (any new answer replaces it), so a
 * page that reads the mode never acts on the old one.
 */
export function shownShop(me: Me | null, noted: NotedMode | null): ShopSummary | null {
  const found = me?.tenants.find((shop) => shop.id === me.tenant_id) ?? null;
  if (found && noted && noted.base === me && noted.tenantId === found.id) {
    return { ...found, workspace_mode: noted.mode };
  }
  return found;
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
