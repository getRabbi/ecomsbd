import '../../data/auth/auth_models.dart';
import '../../design/components/navigation.dart';

/// Where a signed-in seller is: the creator network (the app's front door,
/// network-first D1) or the Workstation (orders, COD, stock), which is its own
/// area with "← Network" (D2). A creator workspace has the Studio only.
enum ShellArea { network, workstation }

/// The five tabs (network-first D4/D5, P7):
///
/// * a shop in the network: Home · Creators · Deals · Messages · More (More
///   holds Payments, Shop profile, Campaigns, Hires, Settings, Workstation);
/// * a shop in its Workstation: Home · Orders · Inbox · Money · More, the
///   business tabs as they were;
/// * a creator workspace: Home · Opportunities · My work · Earnings · Profile.
///
/// There are no modes any more (D3): every shop sees the same network tabs.
List<ShellTab> shellTabs({
  required WorkspaceKind kind,
  ShellArea area = ShellArea.network,
}) {
  if (kind == WorkspaceKind.creator) {
    return const <ShellTab>[
      MarketDestination.home,
      MarketDestination.opportunities,
      MarketDestination.work,
      MarketDestination.earnings,
      MarketDestination.profile,
    ];
  }
  if (area == ShellArea.workstation) return MainDestination.values;
  return const <ShellTab>[
    MainDestination.home,
    MarketDestination.creators,
    MarketDestination.deals,
    MarketDestination.messages,
    MainDestination.more,
  ];
}

/// The tabs for a signed-in profile in [area]. Never called without a
/// profile: the shell shows the splash until it is known.
List<ShellTab> shellTabsFor(
  AccountProfile profile, {
  ShellArea area = ShellArea.network,
}) => shellTabs(
  kind: profile.activeTenant?.kind ?? WorkspaceKind.seller,
  area: area,
);
