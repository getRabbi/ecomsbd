import '../../data/auth/auth_models.dart';
import '../../design/components/navigation.dart';

/// Which five tabs the signed-in shell shows (V5 spec §2.5, WP-M0.5).
///
/// * A shop with the creator marketplace off: Home · Orders · Inbox · Money ·
///   More, exactly as before (gate G-M0).
/// * A shop with `market_enabled` and `MARKET_SELLER_TAB=TAB`: Home · Orders ·
///   Creators · Inbox · More; Money moves to the top of More (and stays on
///   Home's money card).
/// * `MARKET_SELLER_TAB=MORE`: the shop keeps its five; Creators is at the top
///   of More instead.
/// * A creator workspace: Feed · Deals · Earnings · Inbox · Profile.
List<ShellTab> shellTabs({
  required WorkspaceKind kind,
  required bool marketAvailable,
  required String sellerTab,
}) {
  if (kind == WorkspaceKind.creator) {
    return const <ShellTab>[
      MarketDestination.feed,
      MarketDestination.deals,
      MarketDestination.earnings,
      MarketDestination.inbox,
      MarketDestination.profile,
    ];
  }
  if (!marketAvailable || !_creatorsTakeATab(sellerTab)) {
    return MainDestination.values;
  }
  return const <ShellTab>[
    MainDestination.home,
    MainDestination.orders,
    MarketDestination.creators,
    MainDestination.inbox,
    MainDestination.more,
  ];
}

/// What More lists above its groups, for a shop: the destination that lost
/// (or never got) a tab slot. Nothing for a shop with the market off.
enum MorePin { money, creators }

List<MorePin> morePins({
  required WorkspaceKind kind,
  required bool marketAvailable,
  required String sellerTab,
}) {
  if (kind == WorkspaceKind.creator || !marketAvailable) {
    return const <MorePin>[];
  }
  return _creatorsTakeATab(sellerTab)
      ? const <MorePin>[MorePin.money]
      : const <MorePin>[MorePin.creators];
}

/// The tabs for a signed-in profile; no profile yet means a shop.
List<ShellTab> shellTabsFor(AccountProfile? profile) => shellTabs(
  kind: profile?.activeTenant?.kind ?? WorkspaceKind.seller,
  marketAvailable: profile?.marketAvailable ?? false,
  sellerTab: profile?.marketSellerTab ?? 'TAB',
);

List<MorePin> morePinsFor(AccountProfile? profile) => morePins(
  kind: profile?.activeTenant?.kind ?? WorkspaceKind.seller,
  marketAvailable: profile?.marketAvailable ?? false,
  sellerTab: profile?.marketSellerTab ?? 'TAB',
);

bool _creatorsTakeATab(String sellerTab) => sellerTab.toUpperCase() != 'MORE';
