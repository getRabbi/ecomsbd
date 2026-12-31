import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/market/market_v2.dart' show Json;
import '../../data/seller/home.dart';
import '../../design/components/navigation.dart';
import '../../widgets/brand/ecoms_brand_mark.dart';
import '../market_v2/mv_ui.dart';
import 'seller_ui.dart';

/// The five tabs of the shop (M1): Home, Creators, Work, Orders, Payments. Messages and the
/// shop itself are in the bar on top.
enum SellerDestination implements ShellTab {
  home(Icons.home_outlined),
  creators(Icons.search_rounded),
  work(Icons.work_outline_rounded),
  orders(Icons.inventory_2_outlined),
  payments(Icons.account_balance_wallet_outlined);

  const SellerDestination(this.icon);

  @override
  final IconData icon;

  @override
  String labelIn(BuildContext context) => context.mv('sl.tab.$name');
}

/// Where the reader is, and the ways out: notices, messages, the shop.
class SellerTopBar extends StatelessWidget implements PreferredSizeWidget {
  const SellerTopBar({
    required this.title,
    required this.bell,
    required this.messages,
    required this.onMessages,
    required this.onShop,
    super.key,
  });

  final String title;
  final Widget bell;
  final int messages;
  final VoidCallback onMessages;
  final VoidCallback onShop;

  @override
  Size get preferredSize => const Size.fromHeight(56);

  @override
  Widget build(BuildContext context) => AppBar(
    backgroundColor: Colors.white,
    surfaceTintColor: Colors.transparent,
    elevation: 0,
    toolbarHeight: 56,
    automaticallyImplyLeading: false,
    shape: const Border(bottom: BorderSide(color: slLine)),
    titleSpacing: slPage,
    title: Row(
      children: <Widget>[
        const EcomsBrandMark(size: 28),
        const SizedBox(width: 9),
        Expanded(
          child: Text(
            title,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: slTitle,
          ),
        ),
      ],
    ),
    actions: <Widget>[
      bell,
      CountOn(
        count: messages,
        child: IconButton(
          key: const ValueKey<String>('open-messages'),
          onPressed: onMessages,
          tooltip: context.mv('sl.tab.messages'),
          icon: const Icon(Icons.chat_bubble_outline_rounded, size: 23),
          color: slInk,
        ),
      ),
      _ShopButton(onPressed: onShop),
      const SizedBox(width: 6),
    ],
  );
}

/// The shop's letter: its page, plan, settings and the Workstation.
class _ShopButton extends ConsumerWidget {
  const _ShopButton({required this.onPressed});

  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final name =
        ref.watch(authControllerProvider).profile?.activeTenant?.name.trim() ??
        '';
    return IconButton(
      key: const ValueKey<String>('open-shop'),
      onPressed: onPressed,
      tooltip: context.mv('sl.tab.shop'),
      icon: Container(
        width: 32,
        height: 32,
        alignment: Alignment.center,
        decoration: const BoxDecoration(
          color: Color(0xFFFFE1D6),
          borderRadius: BorderRadius.all(Radius.circular(10)),
        ),
        child: Text(
          name.isEmpty ? '?' : name.characters.first.toUpperCase(),
          textScaler: TextScaler.noScaling,
          style: slStrong.copyWith(fontSize: 15, color: slBrandInk),
        ),
      ),
    );
  }
}

/// A number on an icon: what waits, never a total.
class CountOn extends StatelessWidget {
  const CountOn({required this.count, required this.child, super.key});

  final int count;
  final Widget child;

  @override
  Widget build(BuildContext context) => count <= 0
      ? child
      : Badge(
          backgroundColor: slMain,
          textColor: Colors.white,
          offset: const Offset(-4, 4),
          label: Text(
            context.digits(count > 99 ? '99+' : count),
            textScaler: TextScaler.noScaling,
          ),
          child: child,
        );
}

/// The bar at the bottom. It goes away while the keyboard is open (M5).
class SellerBottomBar extends ConsumerWidget {
  const SellerBottomBar({
    required this.current,
    required this.onSelected,
    required this.counts,
    super.key,
  });

  final ShellTab current;
  final ValueChanged<SellerDestination> onSelected;
  final Json? counts;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    if (MediaQuery.viewInsetsOf(context).bottom > 0) {
      return const SizedBox.shrink();
    }
    final waits = tabCounts(counts);
    return DecoratedBox(
      decoration: const BoxDecoration(
        color: Colors.white,
        border: Border(top: BorderSide(color: slLine)),
      ),
      child: SafeArea(
        top: false,
        child: Row(
          children: <Widget>[
            for (final tab in SellerDestination.values)
              Expanded(
                child: _Tab(
                  tab: tab,
                  on: tab == current,
                  count: switch (tab) {
                    SellerDestination.work => waits.work,
                    SellerDestination.payments => waits.payments,
                    _ => 0,
                  },
                  onTap: () => onSelected(tab),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

class _Tab extends StatelessWidget {
  const _Tab({
    required this.tab,
    required this.on,
    required this.count,
    required this.onTap,
  });

  final SellerDestination tab;
  final bool on;
  final int count;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final ink = on ? slBrandInk : slSoft;
    final label = tab.labelIn(context);
    return Semantics(
      button: true,
      selected: on,
      label: count > 0 ? '$label, ${context.digits(count)}' : label,
      excludeSemantics: true,
      child: InkWell(
        key: ValueKey<String>('seller-tab-${tab.name}'),
        onTap: onTap,
        child: SizedBox(
          height: 60,
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: <Widget>[
              CountOn(
                count: count,
                child: Icon(tab.icon, size: 24, color: ink),
              ),
              const SizedBox(height: 3),
              // Five words in 360 px: they grow a little with the reader's letters, not
              // out of their fifth.
              Text(
                label,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                textScaler: MediaQuery.textScalerOf(
                  context,
                ).clamp(maxScaleFactor: 1.15),
                style: slHint.copyWith(
                  fontSize: 11.5,
                  height: 1.2,
                  fontWeight: on ? FontWeight.w800 : FontWeight.w600,
                  color: ink,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
