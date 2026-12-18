import type { Me } from './me.ts';
import type { Gate } from './personas.ts';

/**
 * Network-first D7: every network feature is in one honest state, from one field
 * (`/me.network_features`, resolved by the API's `app/network/features.py`). A
 * screen calls a feature's API only when it is OPEN, and never shows an API error
 * for a switched-off feature: it shows the state instead.
 */
export type FeatureState = 'OPEN' | 'EARLY_ACCESS' | 'NEEDS_APPROVAL' | 'PENDING' | 'DECLINED' | 'COMING_SOON';

export type NetworkFeature = 'deals' | 'campaigns' | 'direct_hire' | 'swarm' | 'cpm' | 'explore' | 'overlays';

const STATES: readonly FeatureState[] = ['OPEN', 'EARLY_ACCESS', 'NEEDS_APPROVAL', 'PENDING', 'DECLINED', 'COMING_SOON'];

/** The public site's / `POST /early-access` name of a feature ("Tell me when it opens"). */
export const EARLY_ACCESS_KEY: Partial<Record<NetworkFeature, string>> = {
  deals: 'commission',
  campaigns: 'campaign',
  direct_hire: 'direct',
  swarm: 'swarm',
  cpm: 'cpm',
};

/** An API from before `network_features`: the old per-capability fields, as they were read. */
function legacy(me: Me, feature: NetworkFeature): FeatureState {
  let on: boolean;
  if (feature === 'explore') on = me.network_browse !== false;
  else if (feature === 'deals') on = me.market_available === true || me.tenants.some((t) => t.id === me.tenant_id && t.kind === 'CREATOR');
  else if (feature === 'overlays') on = false;
  else on = me.hire_available === true;
  if (on) return 'OPEN';
  switch (me.network_status) {
    case 'REQUESTED':
      return 'PENDING';
    case 'DECLINED':
      return 'DECLINED';
    case 'APPROVED':
      return 'EARLY_ACCESS';
    default:
      return 'NEEDS_APPROVAL';
  }
}

/** The state of one feature for the active workspace; `null` until `/me` answers. */
export function featureState(me: Me | null, feature: NetworkFeature): FeatureState | null {
  if (!me) return null;
  const given = me.network_features?.[feature];
  return given && (STATES as readonly string[]).includes(given) ? (given as FeatureState) : legacy(me, feature);
}

/** Whether a screen may call this feature's API now. */
export function featureOpen(me: Me | null, feature: NetworkFeature): boolean {
  return featureState(me, feature) === 'OPEN';
}

/** The action-button gate of a state (see `GatedAction`). */
export function gateOfState(state: FeatureState | null): Gate {
  switch (state) {
    case 'OPEN':
      return 'open';
    case 'PENDING':
      return 'pending';
    case 'DECLINED':
      return 'declined';
    case 'NEEDS_APPROVAL':
      return 'request';
    default:
      return 'closed';
  }
}

/** Built but not open for this workspace yet: the early-access explainer, not an error. */
export function isEarly(state: FeatureState | null): boolean {
  return state === 'EARLY_ACCESS' || state === 'COMING_SOON';
}

/**
 * May this member edit the shop's profile and network settings? `/me` lists the
 * `market.*` permissions only once the shop is verified, but the API takes these edits
 * before that (`profile_access`: the profile feeds the verification checklist). The
 * roles are the API's: OWNER and MANAGER hold `market.manage`.
 */
export function mayEditShopProfile(me: Me | null, can: (permission: string) => boolean): boolean {
  if (can('market.manage')) return true;
  return me !== null && me.market_available !== true && (me.role === 'OWNER' || me.role === 'MANAGER');
}
