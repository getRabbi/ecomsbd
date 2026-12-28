import '../auth/auth_models.dart';

/// Network-first D7 on the phone: every network feature is in one honest state, from one
/// field (`/me.network_features`), the same as the web's `lib/features.ts`. A screen calls
/// a feature's API only when it is open and never shows an API error for a switched-off one.
enum FeatureState {
  open('OPEN'),
  earlyAccess('EARLY_ACCESS'),
  needsApproval('NEEDS_APPROVAL'),
  pending('PENDING'),
  declined('DECLINED'),
  comingSoon('COMING_SOON');

  const FeatureState(this.code);

  final String code;
}

/// What a button that acts towards the other side may do now.
enum Gate { open, pending, declined, request, closed }

/// An API from before `network_features`: the old per-capability fields.
FeatureState _legacy(AccountProfile me, String feature) {
  final on = switch (feature) {
    'explore' => me.networkBrowse,
    'deals' =>
      me.marketAvailable || me.activeTenant?.kind == WorkspaceKind.creator,
    'overlays' => false,
    _ => me.hireAvailable,
  };
  if (on) return FeatureState.open;
  return switch (me.networkStatus) {
    'REQUESTED' => FeatureState.pending,
    'DECLINED' => FeatureState.declined,
    'APPROVED' => FeatureState.earlyAccess,
    _ => FeatureState.needsApproval,
  };
}

/// The state of [feature] for the active workspace; `null` until `/me` answered.
FeatureState? featureState(AccountProfile? me, String feature) {
  if (me == null) return null;
  final given = me.networkFeatures[feature];
  for (final state in FeatureState.values) {
    if (state.code == given) return state;
  }
  return _legacy(me, feature);
}

bool featureOpen(AccountProfile? me, String feature) =>
    featureState(me, feature) == FeatureState.open;

Gate gateOfState(FeatureState? state) => switch (state) {
  FeatureState.open => Gate.open,
  FeatureState.pending => Gate.pending,
  FeatureState.declined => Gate.declined,
  FeatureState.needsApproval => Gate.request,
  _ => Gate.closed,
};

/// What a shop may see of the creators: [browse] needs no verification (`/me` hides
/// `market.view` until then); [deals] is the matched side: the feed, invites, its counts.
({bool browse, bool deals}) shopAccess(AccountProfile? me) {
  bool can(String permission) => me?.can(permission) ?? false;
  return (
    browse:
        can('market.view') || can('hire.manage') || featureOpen(me, 'explore'),
    deals: featureOpen(me, 'deals') && can('market.view'),
  );
}

/// A creator takes deals only once support approved the account.
Gate creatorGate(AccountProfile? me) => switch (me?.networkStatus) {
  'APPROVED' => Gate.open,
  'REQUESTED' => Gate.pending,
  'DECLINED' => Gate.declined,
  _ => Gate.request,
};
