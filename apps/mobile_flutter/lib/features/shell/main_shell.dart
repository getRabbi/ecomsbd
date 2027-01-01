import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/analytics/analytics_providers.dart';
import '../../data/auth/auth_models.dart';
import '../../data/chat_orders/chat_orders.dart';
import '../../data/commerce/list_controllers.dart';
import '../../data/notifications/push_registration.dart';
import '../../design/components/navigation.dart';
import '../../design/components/pills.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../creator_studio/studio_tab.dart';
import '../home/home_screen.dart';
import '../inbox/inbox_screen.dart';
import '../market_seller/creators_tab.dart';
import '../market_seller/seller_deals_screens.dart';
import '../hire/hire_page.dart' show HirePage;
import '../market_deals/deal_inbox.dart' show DealInboxList;
import '../menu/more_screen.dart';
import '../menu/network_more_screen.dart';
import '../money/money_screen.dart';
import '../network/seller_phone_home.dart';
import '../notifications/notification_centre_screen.dart';
import '../orders/orders_screen.dart';
import '../search/search_screen.dart';
import '../shared/responsive.dart';
import '../splash/splash_screen.dart';
import 'shell_tabs.dart';

/// The signed-in shell (network-first P7).
///
/// A shop lands in the creator network: Home · Creators · Deals · Messages ·
/// More. Its Workstation (orders, COD, stock) is its own area, opened from
/// the top bar or More, with the business tabs Home · Orders · Inbox · Money ·
/// More and "← Network" to come back (D2). A creator workspace has its Studio
/// tabs. Until the profile is known the splash stays up, so a creator never
/// sees a shop's tabs for a frame.
///
/// Tab state is kept in an [IndexedStack] so scroll position and any in-progress
/// form survive switching tabs — a seller mid-way through entering an order must
/// not lose it by glancing at Money.
class MainShell extends ConsumerStatefulWidget {
  const MainShell({super.key, this.initialTab = MainDestination.home});

  /// [MainDestination.home] opens the network; any other business tab opens
  /// the Workstation on that tab.
  final MainDestination initialTab;

  @override
  ConsumerState<MainShell> createState() => MainShellState();
}

class MainShellState extends ConsumerState<MainShell> {
  late ShellArea _area = widget.initialTab == MainDestination.home
      ? ShellArea.network
      : ShellArea.workstation;
  late ShellTab _current = widget.initialTab;

  /// Tabs the seller has actually opened in the current area.
  ///
  /// An [IndexedStack] builds every child eagerly, so every tab used to
  /// load their data during launch. Unopened tabs are a placeholder until
  /// first use; opened ones stay mounted, which is what keeps scroll position
  /// and half-entered forms alive across a tab switch.
  late final Set<ShellTab> _opened = <ShellTab>{widget.initialTab};

  StreamSubscription<Map<String, dynamic>>? _pushTaps;

  /// Which area is showing; read by tests.
  ShellArea get area => _area;

  @override
  void initState() {
    super.initState();
    // A tapped push lands on what it is about: a chat order opens the Inbox.
    _pushTaps = pushTaps().listen(_openFromPush);
    unawaited(
      initialPushTap().then((data) {
        if (data != null && mounted) _openFromPush(data);
      }),
    );
  }

  @override
  void dispose() {
    unawaited(_pushTaps?.cancel());
    super.dispose();
  }

  bool get _isShop =>
      ref.read(authControllerProvider).profile?.activeTenant?.kind !=
      WorkspaceKind.creator;

  void _openFromPush(Map<String, dynamic> data) {
    if (!_isShop) return;
    if (data['route'] == 'inbox' || data['kind'] == 'CHAT_ORDER_READY') {
      ref.invalidate(chatDraftsProvider);
      ref.invalidate(chatOrderSummaryProvider);
      _openWorkstation(MainDestination.inbox);
    }
  }

  void _select(ShellTab destination) {
    setState(() {
      _current = destination;
      _opened.add(destination);
    });
  }

  /// Switch areas; each area starts fresh on [tab] (its Home by default).
  void _enter(ShellArea area, ShellTab tab) {
    setState(() {
      if (_area != area) {
        _area = area;
        _opened.clear();
      }
      _current = tab;
      _opened.add(tab);
    });
  }

  void _openWorkstation([ShellTab tab = MainDestination.home]) =>
      _enter(ShellArea.workstation, tab);

  void _openNetwork([ShellTab tab = MainDestination.home]) =>
      _enter(ShellArea.network, tab);

  void _openSearch() {
    Navigator.of(
      context,
    ).push(MaterialPageRoute<void>(builder: (_) => const GlobalSearchScreen()));
  }

  /// Route names used by Home, Money, More and the Studio.
  ///
  /// `orders:<group>` opens the Workstation's Orders on one filter group,
  /// e.g. `orders:confirmed` for orders waiting for a courier booking.
  void _navigateByName(String name) {
    final parts = name.split(':');
    switch (parts.first) {
      case 'orders':
        if (parts.length > 1) {
          final group = OrderFilterGroup.values.where(
            (value) => value.name == parts[1],
          );
          if (group.isNotEmpty) {
            ref.read(orderListProvider.notifier).setGroup(group.first);
          }
        }
        _openWorkstation(MainDestination.orders);
      case 'inbox':
        _openWorkstation(MainDestination.inbox);
      case 'money':
        _openWorkstation(MainDestination.money);
      case 'insights':
        unawaited(
          Navigator.of(
            context,
          ).push(MaterialPageRoute<void>(builder: (_) => const InsightsPage())),
        );
      case 'workstation':
        _openWorkstation();
      case 'network':
        _openNetwork();
      case 'creators':
        _openNetwork(MarketDestination.creators);
      case 'deals':
        _openNetwork(MarketDestination.deals);
      case 'messages':
        _openNetwork(MarketDestination.messages);
      case 'opportunities':
        _select(MarketDestination.opportunities);
      case 'work':
        _select(MarketDestination.work);
      case 'earnings':
        _select(MarketDestination.earnings);
      case 'profile':
        _select(MarketDestination.profile);
      case 'home':
        _select(MainDestination.home);
      default:
        _select(MainDestination.more);
    }
  }

  /// The body for one tab, or a placeholder if it has never been opened.
  Widget _tabBody(ShellTab tab, {required bool shop}) {
    if (!_opened.contains(tab)) {
      return const SizedBox.shrink();
    }
    if (!shop) {
      return tab is MarketDestination
          ? StudioTab(destination: tab, onNavigate: _navigateByName)
          : const SizedBox.shrink();
    }
    if (_area == ShellArea.workstation) {
      return switch (tab) {
        MainDestination.home => HomeScreen(onNavigate: _navigateByName),
        MainDestination.orders => OrdersScreen(onNavigate: _navigateByName),
        MainDestination.inbox => InboxScreen(onNavigate: _navigateByName),
        MainDestination.money => MoneyScreen(onNavigate: _navigateByName),
        MainDestination.more => MoreScreen(onNavigate: _navigateByName),
        _ => const SizedBox.shrink(),
      };
    }
    return switch (tab) {
      MainDestination.home => SellerPhoneHome(onNavigate: _navigateByName),
      MarketDestination.creators => const CreatorsTab(),
      MarketDestination.deals => const CreatorsTab(
        section: CreatorsSection.deals,
      ),
      MarketDestination.messages => const SellerMessagesTab(),
      MainDestination.more => NetworkMoreScreen(onNavigate: _navigateByName),
      _ => const SizedBox.shrink(),
    };
  }

  @override
  Widget build(BuildContext context) {
    final profile = ref.watch(authControllerProvider).profile;
    // No default-to-shop tabs: the splash stays until the profile says which
    // workspace this is.
    if (profile == null) return const SplashScreen();
    final shop = profile.activeTenant?.kind != WorkspaceKind.creator;
    final tabs = shellTabsFor(profile, area: shop ? _area : ShellArea.network);
    // A workspace switch can take the current tab away: land on the first.
    if (!tabs.contains(_current)) {
      _current = tabs.first;
    }
    _opened.add(_current);
    final current = _current;
    final workstation = shop && _area == ShellArea.workstation;

    final List<Widget> actions;
    if (!shop) {
      actions = <Widget>[
        GlassIconButton(
          key: const ValueKey<String>('studio-chats'),
          icon: Icons.forum_outlined,
          tooltip: context.tr('net.messages'),
          onPressed: () => Navigator.of(context).push(
            MaterialPageRoute<void>(
              builder: (context) => HirePage(
                title: context.tr('net.messages'),
                children: const <Widget>[DealInboxList()],
              ),
            ),
          ),
        ),
        _notifications(context),
      ];
    } else if (workstation) {
      actions = <Widget>[
        GlassIconButton(
          icon: Icons.add_rounded,
          tooltip: context.tr('nav.newOrderTooltip'),
          onPressed: () => _select(MainDestination.orders),
        ),
        GlassIconButton(
          icon: Icons.search_rounded,
          tooltip: context.tr('nav.searchTooltip'),
          onPressed: _openSearch,
        ),
        _notifications(context),
      ];
    } else {
      actions = <Widget>[
        GlassIconButton(
          key: const ValueKey<String>('open-workstation'),
          icon: Icons.storefront_rounded,
          tooltip: context.tr(
            profile.workstationUsed ? 'np.workstation' : 'np.setUpWorkstation',
          ),
          onPressed: _openWorkstation,
        ),
        _notifications(context),
      ];
    }

    // Every tab, Home included, starts below the bar on the light page: the
    // Home summary is a card in the page, not a full-bleed band under it.
    return EcomsbdScaffold(
      topBar: GlassTopBar(
        // In the Workstation the title stays and "← Network" sits before it,
        // icon only, so three actions still fit a 320dp phone.
        leading: workstation
            ? Row(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  _BackToNetwork(onPressed: _openNetwork),
                  const SizedBox(width: EcomsbdSpacing.xs),
                  Flexible(child: BrandPill(label: current.labelIn(context))),
                ],
              )
            : BrandPill(label: current.labelIn(context)),
        actions: actions,
      ),
      bottomBar: BottomGlassNavigation<ShellTab>(
        current: current,
        destinations: tabs,
        onSelected: _select,
      ),
      child: ContentWidthLimit(
        child: IndexedStack(
          index: tabs.indexOf(current),
          children: <Widget>[
            for (final tab in tabs)
              KeyedSubtree(
                key: ValueKey<String>('${_area.name}-$tab'),
                child: _tabBody(tab, shop: shop),
              ),
          ],
        ),
      ),
    );
  }

  Widget _notifications(BuildContext context) => _NotificationButton(
    onPressed: () => Navigator.of(context).push(
      MaterialPageRoute<void>(builder: (_) => const NotificationCentreScreen()),
    ),
  );
}

/// "← Network": the Workstation's way back to the creator network (D2).
class _BackToNetwork extends StatelessWidget {
  const _BackToNetwork({required this.onPressed});

  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    final label = context.tr('np.backToNetwork');
    return Tooltip(
      message: label,
      child: Semantics(
        button: true,
        label: label,
        child: GlassTopPill(
          key: const ValueKey<String>('back-to-network'),
          onTap: onPressed,
          padding: EdgeInsets.zero,
          blur: false,
          child: const SizedBox(
            width: EcomsbdTouch.minTarget,
            child: Icon(Icons.arrow_back_rounded, size: 21),
          ),
        ),
      ),
    );
  }
}

/// The bell, with the unread count on it.
///
/// The count is a plain number rather than a red dot: master spec section 94
/// is about the seller being able to find out how much needs them, and "3"
/// answers that where a dot only says "something".
///
/// The badge sits *inside* the button's 48dp square. The action pill clips to
/// its rounded outline, so a badge hung off the corner of the button (as it
/// once was) had its top sliced off by the pill edge. Keeping it within the
/// square keeps it within the pill, on every tab and at every width, without
/// moving the header.
class _NotificationButton extends ConsumerWidget {
  const _NotificationButton({required this.onPressed});

  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final unread = ref.watch(unreadNotificationCountProvider).valueOrNull ?? 0;

    return SizedBox.square(
      dimension: EcomsbdTouch.minTarget,
      child: Stack(
        clipBehavior: Clip.none,
        children: <Widget>[
          Positioned.fill(
            child: GlassIconButton(
              icon: unread > 0
                  ? Icons.notifications_active_rounded
                  : Icons.notifications_none_rounded,
              tooltip: unread > 0
                  ? context.tr('nav.unreadTooltip', <String, Object?>{
                      'count': unread,
                    })
                  : context.tr('nav.notificationsTooltip'),
              onPressed: onPressed,
            ),
          ),
          if (unread > 0)
            PositionedDirectional(
              top: NotificationCountBadge.inset,
              end: NotificationCountBadge.inset,
              // The tooltip already carries the count for a screen reader.
              child: IgnorePointer(
                child: ExcludeSemantics(
                  child: NotificationCountBadge(count: unread),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

/// The red count on the bell: `1`–`9`, `10`–`99`, then `99+`.
///
/// A fixed-height capsule that grows sideways only, so a three-character count
/// never pushes it past the top of the bar. Its text ignores the system font
/// scale: at 200% a 10sp digit would outgrow any badge that still fits the bar,
/// and the count is read out in full from the button's tooltip regardless.
class NotificationCountBadge extends StatelessWidget {
  const NotificationCountBadge({required this.count, super.key});

  final int count;

  /// Distance from the top and trailing edges of the 48dp button square.
  static const double inset = 5;

  static const double height = 16;

  /// The text shown for [count].
  static String labelFor(int count) => count > 99 ? '99+' : '$count';

  @override
  Widget build(BuildContext context) {
    return Container(
      height: height,
      constraints: const BoxConstraints(minWidth: height),
      padding: const EdgeInsets.symmetric(horizontal: 4),
      alignment: Alignment.center,
      decoration: BoxDecoration(
        color: EcomsbdColors.red,
        borderRadius: BorderRadius.circular(height / 2),
        // A hairline in the bar's own colour, so the badge reads as sitting on
        // the bell rather than merging into it.
        border: Border.all(color: Colors.white, width: 1.2),
      ),
      child: Text(
        labelFor(count),
        maxLines: 1,
        softWrap: false,
        textAlign: TextAlign.center,
        textScaler: TextScaler.noScaling,
        style: EcomsbdType.chip.copyWith(
          color: Colors.white,
          fontSize: 10,
          fontWeight: FontWeight.w800,
          height: 1,
          letterSpacing: 0,
          leadingDistribution: TextLeadingDistribution.even,
        ),
      ),
    );
  }
}
