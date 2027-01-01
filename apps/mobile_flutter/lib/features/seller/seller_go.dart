import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/seller/home.dart';
import '../hire/hire_screens.dart' show HireScreen;
import 'analytics_page.dart';
import 'chats_screen.dart';
import 'creator_screen.dart';
import 'pay_screen.dart';
import 'post_screen.dart';
import 'review_screen.dart';
import 'seller_ui.dart';
import 'shop_screen.dart';

/// Where things of the shop open. A part of a tab is a name after a colon
/// (`work:requests`, `orders:confirm`, `payments:bills`); the shell opens the tab and the
/// tab reads its part here.

final workPartProvider = StateProvider<String?>((ref) => null);
final orderStepProvider = StateProvider<String?>((ref) => null);
final payPartProvider = StateProvider<String?>((ref) => null);
final findGoalProvider = StateProvider<String?>((ref) => null);

/// A tab that a page above the shell asked for.
final shellGoProvider = StateProvider<String?>((ref) => null);

/// From any page back to a tab of the shell.
void goTo(BuildContext context, WidgetRef ref, String name) {
  ref.read(shellGoProvider.notifier).state = name;
  Navigator.of(context).popUntil((route) => route.isFirst);
}

/// Opens what a need is about.
void openNeed(
  BuildContext context,
  SellerNeed need,
  ValueChanged<String> onNavigate,
) {
  void page(Widget page) => unawaited(openSeller<void>(context, page));
  final id = need.id;
  switch (need.kind) {
    case 'DRAFT' when id != null:
      page(ReviewScreen(hireId: id));
    case 'POST' || 'PAY_JOB' when id != null:
      page(HireScreen(hireId: id));
    case 'PAY' || 'PROBLEM' when id != null:
      page(PayScreen(paymentId: id));
    case 'PAY' || 'PAY_JOBS' || 'PAY_JOB':
      onNavigate('payments:due');
    case 'PROBLEM':
      onNavigate('payments:problems');
    case 'BILL':
      onNavigate('payments:bills');
    case 'CHECK':
      onNavigate('inbox');
    case 'CALL':
      onNavigate('sellerOrders:confirm');
    case 'SEND':
      onNavigate('sellerOrders:ship');
    case 'REQUEST' || 'SAMPLE':
      onNavigate('work:requests');
    case 'BID' || 'DRAFT' || 'POST':
      onNavigate('work:jobs');
    case 'MESSAGE':
      page(const ChatsScreen());
    default:
      page(const ShopScreen());
  }
}

void openShop(BuildContext context, {String? part}) =>
    unawaited(openSeller<void>(context, ShopScreen(part: part)));

/// Post a product, or change one that is out.
void openPost(BuildContext context, {String? listingId, String? productId}) =>
    unawaited(
      openSeller<void>(
        context,
        PostProductScreen(listingId: listingId, productId: productId),
      ),
    );

/// Where a shop without a live product gets one on again: its products, or a new one.
({String label, VoidCallback go})? sellAgain(
  BuildContext context,
  SellingState now,
  ValueChanged<String> onNavigate,
) => switch (now) {
  SellingState.live => null,
  SellingState.post => (label: 's.home.post', go: () => openPost(context)),
  _ => (
    label: switch (now) {
      SellingState.resume => 's.prod.resume',
      SellingState.draft => 's.ready.draftGo',
      _ => 's.ready.see',
    },
    go: () => onNavigate('work:products'),
  ),
};

void openCreator(
  BuildContext context,
  String handle, {
  String? goal,
  String? packageId,
}) => unawaited(
  openSeller<void>(
    context,
    CreatorScreen(handle: handle, goal: goal, packageId: packageId),
  ),
);

void openAnalytics(BuildContext context) =>
    unawaited(openSeller<void>(context, const SellerAnalyticsPage()));
