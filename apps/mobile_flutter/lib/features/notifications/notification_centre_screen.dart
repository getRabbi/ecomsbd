import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../core/money.dart';
import '../../data/analytics/analytics_providers.dart';
import '../../data/analytics/models.dart';
import '../../data/commerce/paged_list_controller.dart';
import '../../design/components/badges.dart';
import '../../design/components/cards.dart';
import '../../design/components/surfaces.dart';
import '../../design/glass.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_refresh.dart';
import '../imports/imports_screen.dart';
import '../insights/rto_screen.dart';
import '../money/cases_screen.dart';
import '../money/payouts_screen.dart';
import '../money/receivables_screen.dart';
import '../billing/workstation_screen.dart';
import '../creator_studio/studio_deals.dart';
import '../customers/customers_screen.dart';
import '../hire/hire_screens.dart';
import '../market_seller/seller_deals_screens.dart';
import '../orders/call_queue_screen.dart';
import '../orders/order_detail_screen.dart';
import '../forecasting/forecast_screen.dart';
import '../procurement/procurement_screen.dart';
import '../products/products_screen.dart';
import '../settings/courier_accounts_screen.dart';
import '../shared/data_state.dart';
import '../shared/inputs.dart';
import '../shared/responsive.dart';

/// The categories a seller can filter by, in the order the Settings screen
/// lists them. The server decides which ones a member receives at all.
const List<String> notificationCategories = <String>[
  'MONEY',
  'RECONCILIATION',
  'COURIER',
  'RETURNS',
  'INVENTORY',
  'IMPORTS',
  'CRM',
  'ORDERS',
];

IconData notificationCategoryIcon(String category) => switch (category) {
  'MONEY' => Icons.payments_rounded,
  'RECONCILIATION' => Icons.rule_rounded,
  'COURIER' => Icons.local_shipping_rounded,
  'RETURNS' => Icons.assignment_return_rounded,
  'INVENTORY' => Icons.inventory_2_rounded,
  'IMPORTS' => Icons.upload_file_rounded,
  'ORDERS' => Icons.forum_rounded,
  _ => Icons.insights_rounded,
};

/// The screen a notification opens, from the target the server attached.
///
/// Only screens that stand on their own are opened. A target this build does
/// not know opens nothing — the row already says what happened, and landing on
/// the wrong screen is worse than staying put.
/// How the centre groups notifications: what needs the seller first, then
/// what happened, then what could grow the business.
enum NotificationGroup { action, updates, growth }

NotificationGroup notificationGroupOf(AppNotification notification) {
  final kind = notification.kind;
  if (kind == 'WEEKLY_SUMMARY' ||
      kind.contains('MILESTONE') ||
      kind.contains('TREND') ||
      kind.contains('REPEAT') ||
      notification.category == 'CRM') {
    return NotificationGroup.growth;
  }
  if (!notification.isResolved &&
      notification.severity != NotificationSeverity.info) {
    return NotificationGroup.action;
  }
  return NotificationGroup.updates;
}

Widget? notificationDestination(AppNotification notification) {
  final id = notification.targetId;
  final target = notification.payload['target'];
  final deal = target is Map && '${target['event']}'.startsWith('REVIEW')
      ? target['contract_id'] as String?
      : null;
  return switch (notification.targetRoute) {
    'customers' => const CustomersScreen(initialSegment: 'FOLLOW_UP_DUE'),
    'receivables' => const ReceivablesScreen(),
    'payouts' || 'payout' => const PayoutsScreen(),
    'reconciliation' || 'reconciliation_case' => const CasesScreen(),
    'returns' => const RtoScreen(),
    'import' || 'imports' => const ImportsScreen(),
    'courier_account' || 'courier_accounts' => const CourierAccountsScreen(),
    'product' || 'products' => const ProductsScreen(),
    'order' when id != null => OrderDetailScreen(orderId: id),
    'hire_seller' || 'hire_studio' when id != null => HireScreen(hireId: id),
    // A review notice of a deal: that deal first, its reviews open.
    'market_seller' when deal != null => SellerContractsScreen(
      reviewsFor: deal,
    ),
    'market_studio' when deal != null => StudioDealsPage(reviewsFor: deal),
    // V4 WP3.2: the customer pressed 3 on the confirmation call.
    'call_queue' => const CallQueueScreen(),
    'purchase_order' when id != null => PurchaseOrderScreen(orderId: id),
    'purchase_order' ||
    'purchase_orders' ||
    'payables' => const ProcurementScreen(),
    'forecasting' => const ForecastScreen(),
    // Plans Q3: the low-balance notice opens on the packs.
    'billing'
        when (notification.payload['target'] as Map?)?['action'] == 'top_up' =>
      const WorkstationScreen(topUp: true),
    'billing' => const WorkstationScreen(),
    _ => null,
  };
}

/// The in-app notification centre.
///
/// Master spec section 94: *"push is not enough."* A seller who has
/// notifications switched off, or who missed one on the bus, still has to be
/// able to find out that delivered parcels were never paid for — so everything
/// the server raised lives here.
///
/// Ordered by arrival rather than by amount on purpose. The seller opens this
/// to see what changed since they last looked; the Money screen is where they
/// work through a backlog by size.
class NotificationCentreScreen extends ConsumerWidget {
  const NotificationCentreScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(notificationListProvider);
    final controller = ref.read(notificationListProvider.notifier);
    final unread = state.items.where((item) => !item.isRead).length;
    final grouped = <AppNotification>[
      for (final group in NotificationGroup.values)
        ...state.items.where((item) => notificationGroupOf(item) == group),
    ];
    final groupStarts = <String, NotificationGroup>{};
    for (final group in NotificationGroup.values) {
      for (final item in grouped) {
        if (notificationGroupOf(item) == group) {
          groupStarts[item.id] = group;
          break;
        }
      }
    }

    return Scaffold(
      backgroundColor: EcomsbdColors.background,
      body: EcomsbdBackground(
        child: SafeArea(
          child: ContentWidthLimit(
            child: EcomsRefresh(
              edgeOffset: EcomsbdLayout.pushedRefreshOffset,
              onRefresh: controller.refresh,
              child: ListView(
                padding: const EdgeInsets.fromLTRB(
                  EcomsbdSpacing.page,
                  EcomsbdLayout.pushedTopPadding,
                  EcomsbdSpacing.page,
                  EcomsbdSpacing.xxl,
                ),
                children: <Widget>[
                  Row(
                    children: <Widget>[
                      IconButton(
                        onPressed: () => Navigator.of(context).maybePop(),
                        icon: const Icon(Icons.arrow_back_rounded),
                        tooltip: context.tr('common.back'),
                      ),
                      const Spacer(),
                      if (unread > 0)
                        TextButton(
                          onPressed: () async {
                            await controller.markAllRead();
                            ref.invalidate(unreadNotificationCountProvider);
                          },
                          child: Text(context.tr('common.markRead')),
                        ),
                    ],
                  ),
                  PageHeader(
                    eyebrow: context.tr('notif.eyebrow'),
                    title: context.tr('notif.title'),
                    description: context.tr('notif.description'),
                  ),
                  if (state.isStale) ...<Widget>[
                    StaleDataNotice(
                      fetchedAt: state.fetchedAt,
                      onRetry: controller.refresh,
                    ),
                    const SizedBox(height: EcomsbdSpacing.sm),
                  ],
                  Wrap(
                    spacing: EcomsbdSpacing.xs,
                    runSpacing: EcomsbdSpacing.xs,
                    children: <Widget>[
                      FilterToggle(
                        label: context.tr('notif.everything'),
                        selected: !controller.unreadOnly,
                        onChanged: (_) => controller.setUnreadOnly(false),
                      ),
                      FilterToggle(
                        label: context.tr('notif.unread'),
                        selected: controller.unreadOnly,
                        onChanged: (selected) =>
                            controller.setUnreadOnly(selected),
                      ),
                    ],
                  ),
                  const SizedBox(height: EcomsbdSpacing.xs),
                  // One scrolling row: wrapped, the categories took three
                  // rows of a phone screen before the first notification.
                  SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: Row(
                      children: <Widget>[
                        FilterToggle(
                          label: context.tr('notif.cat.all'),
                          selected: controller.category == null,
                          onChanged: (_) => controller.setCategory(null),
                        ),
                        for (final category in notificationCategories) ...[
                          const SizedBox(width: EcomsbdSpacing.xs),
                          FilterToggle(
                            label: context.tr('notif.cat.$category'),
                            selected: controller.category == category,
                            onChanged: (selected) => controller.setCategory(
                              selected ? category : null,
                            ),
                          ),
                        ],
                      ],
                    ),
                  ),
                  const SizedBox(height: EcomsbdSpacing.sm),
                  PagedListBody<AppNotification>(
                    // Grouped, keeping the server's newest-first order inside
                    // each group.
                    state: PagedListState<AppNotification>(
                      items: grouped,
                      isLoading: state.isLoading,
                      isLoadingMore: state.isLoadingMore,
                      hasMore: state.hasMore,
                      nextCursor: state.nextCursor,
                      error: state.error,
                      origin: state.origin,
                      fetchedAt: state.fetchedAt,
                    ),
                    onRetry: controller.refresh,
                    onLoadMore: controller.loadMore,
                    emptyIcon: Icons.notifications_none_rounded,
                    emptyTitle: controller.unreadOnly
                        ? context.tr('notif.nothingUnread')
                        : context.tr('activity.nothingTitle'),
                    emptyMessage: context.tr('activity.nothingBody'),
                    itemBuilder: (context, notification) => Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: <Widget>[
                        if (groupStarts[notification.id] case final group?)
                          Padding(
                            padding: const EdgeInsets.fromLTRB(
                              2,
                              EcomsbdSpacing.xs,
                              2,
                              EcomsbdSpacing.xs,
                            ),
                            child: Text(
                              context.tr('ng.${group.name}').toUpperCase(),
                              style: trackedFor(
                                context.tr('ng.${group.name}'),
                                EcomsbdType.eyebrow.copyWith(
                                  color: group == NotificationGroup.action
                                      ? EcomsbdColors.orange
                                      : EcomsbdColors.muted,
                                ),
                              ),
                            ),
                          ),
                        Padding(
                          padding: const EdgeInsets.only(
                            bottom: EcomsbdSpacing.sm,
                          ),
                          child: NotificationRow(
                            notification: notification,
                            onTap: () => _open(context, ref, notification),
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Future<void> _open(
    BuildContext context,
    WidgetRef ref,
    AppNotification notification,
  ) async {
    if (!notification.isRead) {
      try {
        await ref
            .read(notificationListProvider.notifier)
            .markRead(notification.id);
        ref.invalidate(unreadNotificationCountProvider);
      } on ApiError catch (error) {
        if (context.mounted) {
          ScaffoldMessenger.of(
            context,
          ).showSnackBar(SnackBar(content: Text(error.displayMessage)));
        }
      }
    }
    if (!context.mounted) return;
    if (notification.kind == 'WEEKLY_SUMMARY') {
      await showModalBottomSheet<void>(
        context: context,
        isScrollControlled: true,
        backgroundColor: Colors.transparent,
        builder: (_) => WeeklySummarySheet(payload: notification.payload),
      );
      return;
    }
    final destination = notificationDestination(notification);
    if (destination != null) {
      await Navigator.of(
        context,
      ).push(MaterialPageRoute<void>(builder: (_) => destination));
    }
  }
}

class NotificationRow extends StatelessWidget {
  const NotificationRow({required this.notification, super.key, this.onTap});

  final AppNotification notification;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final tone = notification.isResolved
        ? Tone.neutral
        : severityTone(notification.severity);

    return GlassCard(
      onTap: onTap,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: <Widget>[
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Padding(
                padding: const EdgeInsets.only(
                  top: 1,
                  right: EcomsbdSpacing.xs,
                ),
                child: Icon(
                  notificationCategoryIcon(notification.category),
                  size: 18,
                  color: tone.ink,
                  semanticLabel: context.tr(
                    'notif.cat.${notification.category}',
                  ),
                ),
              ),
              // A dot rather than a bold typeface: bold on a glass surface at
              // 360dp is hard to tell from regular weight.
              if (!notification.isRead)
                Container(
                  width: 8,
                  height: 8,
                  margin: const EdgeInsets.only(
                    top: 6,
                    right: EcomsbdSpacing.xs,
                  ),
                  decoration: BoxDecoration(
                    color: tone.ink,
                    shape: BoxShape.circle,
                  ),
                ),
              Expanded(
                child: Text(notification.title, style: EcomsbdType.bodyStrong),
              ),
              const SizedBox(width: EcomsbdSpacing.xs),
              Flexible(
                // Resolved replaces the severity: the problem it named has
                // cleared, and a red "Critical" on it would say otherwise.
                child: notification.isResolved
                    ? StatusChip(
                        label: context.tr('notif.resolved'),
                        tone: Tone.good,
                      )
                    : StatusChip(
                        label: severityLabel(context, notification.severity),
                        tone: tone,
                      ),
              ),
            ],
          ),
          const SizedBox(height: EcomsbdSpacing.xs),
          Text(
            notification.body,
            style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
          ),
          const SizedBox(height: EcomsbdSpacing.xs),
          Row(
            children: <Widget>[
              Expanded(
                child: Text(
                  formatRelative(notification.createdAt),
                  style: EcomsbdType.chip.copyWith(color: EcomsbdColors.muted),
                ),
              ),
              if (notification.amount.paisa != 0)
                Text(notification.amount.format(), style: EcomsbdType.money),
            ],
          ),
        ],
      ),
    );
  }
}

Tone severityTone(NotificationSeverity severity) => switch (severity) {
  NotificationSeverity.critical => Tone.bad,
  NotificationSeverity.warning => Tone.warning,
  NotificationSeverity.action => Tone.info,
  NotificationSeverity.info => Tone.neutral,
};

String severityLabel(BuildContext context, NotificationSeverity severity) =>
    switch (severity) {
      NotificationSeverity.critical => context.tr('severity.critical'),
      NotificationSeverity.warning => context.tr('severity.warning'),
      NotificationSeverity.action => context.tr('severity.action'),
      NotificationSeverity.info => context.tr('severity.info'),
    };

/// The Friday summary, opened from its notification.
///
/// Reads the figures out of the notification's own payload rather than
/// recomputing them. Master spec section 23's summary is a statement about a
/// week that has ended; recalculating it from today's data would silently
/// rewrite what the seller was told on Friday evening.
class WeeklySummarySheet extends StatelessWidget {
  const WeeklySummarySheet({required this.payload, super.key});

  final Map<String, dynamic> payload;

  @override
  Widget build(BuildContext context) {
    final rows = <(String, String)>[
      (context.tr('week.orders'), '${payload['order_count'] ?? 0}'),
      (context.tr('week.delivered'), '${payload['delivered_count'] ?? 0}'),
      (context.tr('week.returned'), '${payload['return_count'] ?? 0}'),
      (context.tr('week.sales'), _money(payload['sales_paisa'])),
      (
        context.tr('week.contributionProfit'),
        _money(payload['contribution_profit_paisa']),
      ),
      (context.tr('week.returnLoss'), _money(payload['return_loss_paisa'])),
      (context.tr('week.adSpend'), _money(payload['ad_spend_paisa'])),
      (
        context.tr('week.codOutstanding'),
        _money(payload['cod_outstanding_paisa']),
      ),
      (context.tr('week.overdue'), _money(payload['overdue_paisa'])),
      (context.tr('week.openMismatches'), '${payload['mismatch_count'] ?? 0}'),
    ];

    return Container(
      decoration: const BoxDecoration(
        color: EcomsbdColors.backgroundLight,
        borderRadius: BorderRadius.vertical(
          top: Radius.circular(EcomsbdRadii.lg),
        ),
      ),
      padding: const EdgeInsets.fromLTRB(
        EcomsbdSpacing.lg,
        EcomsbdSpacing.md,
        EcomsbdSpacing.lg,
        EcomsbdSpacing.xl,
      ),
      child: SingleChildScrollView(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: <Widget>[
            Text(context.tr('notif.yourWeek'), style: EcomsbdType.sectionTitle),
            const SizedBox(height: 3),
            Text(
              '${payload['week_start'] ?? ''} to ${payload['week_end'] ?? ''}',
              style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
            ),
            const SizedBox(height: EcomsbdSpacing.md),
            for (final (label, value) in rows)
              Padding(
                padding: const EdgeInsets.only(bottom: EcomsbdSpacing.xs),
                child: Row(
                  children: <Widget>[
                    Expanded(
                      child: Text(
                        label,
                        style: EcomsbdType.caption.copyWith(
                          color: EcomsbdColors.muted,
                        ),
                      ),
                    ),
                    Text(value, style: EcomsbdType.money),
                  ],
                ),
              ),
            const SizedBox(height: EcomsbdSpacing.sm),
            _Ranking(
              title: context.tr('week.bestProduct'),
              entry: payload['best_product'],
              note: payload['ranking_note'] as String?,
            ),
            _Ranking(
              title: context.tr('week.worstProduct'),
              entry: payload['worst_product'],
              note: payload['ranking_note'] as String?,
            ),
            _Ranking(
              title: context.tr('week.bestCourier'),
              entry: payload['best_courier'],
              note: payload['courier_note'] as String?,
              isRate: true,
            ),
            _Ranking(
              title: context.tr('week.worstCourier'),
              entry: payload['worst_courier'],
              note: payload['courier_note'] as String?,
              isRate: true,
            ),
            if (payload['creators'] case final Map<String, dynamic> creators)
              _CreatorWeek(creators: creators),
          ],
        ),
      ),
    );
  }

  static String _money(Object? paisa) {
    if (paisa is! int) return '—';
    return Money(paisa).format();
  }
}

/// V5 WP-M6.2: the week's creator ROI, shown only when creators brought,
/// delivered or lost an order for the shop that week.
class _CreatorWeek extends StatelessWidget {
  const _CreatorWeek({required this.creators});

  final Map<String, dynamic> creators;

  @override
  Widget build(BuildContext context) {
    final top = creators['top_creator'] as Map<String, dynamic>?;
    final rows = <(String, String)>[
      (
        context.tr('week.creators.attributed'),
        '${creators['attributed_orders'] ?? 0}',
      ),
      (
        context.tr('week.creators.delivered'),
        '${creators['delivered_orders'] ?? 0}',
      ),
      (
        context.tr('week.creators.returned'),
        '${creators['returned_orders'] ?? 0}',
      ),
      (
        context.tr('week.creators.sales'),
        WeeklySummarySheet._money(creators['sales_paisa']),
      ),
      (
        context.tr('week.creators.cost'),
        WeeklySummarySheet._money(creators['commission_cost_paisa']),
      ),
      (
        context.tr('week.creators.costPerDelivered'),
        WeeklySummarySheet._money(creators['cost_per_delivered_paisa']),
      ),
      (
        context.tr('week.creators.adCostPerDelivered'),
        WeeklySummarySheet._money(creators['ad_cost_per_delivered_paisa']),
      ),
      (
        context.tr('week.creators.net'),
        WeeklySummarySheet._money(creators['net_contribution_paisa']),
      ),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        const SizedBox(height: EcomsbdSpacing.sm),
        Text(context.tr('week.creators'), style: EcomsbdType.sectionTitle),
        const SizedBox(height: EcomsbdSpacing.xs),
        for (final (label, value) in rows)
          Padding(
            padding: const EdgeInsets.only(bottom: EcomsbdSpacing.xs),
            child: Row(
              children: <Widget>[
                Expanded(
                  child: Text(
                    label,
                    style: EcomsbdType.caption.copyWith(
                      color: EcomsbdColors.muted,
                    ),
                  ),
                ),
                Text(value, style: EcomsbdType.money),
              ],
            ),
          ),
        if (top != null)
          Text(
            context.tr('week.creators.top', <String, Object?>{
              'name': top['handle'] == null
                  ? top['name']
                  : '${top['name']} (@${top['handle']})',
              'count': top['delivered'] ?? 0,
            }),
            style: EcomsbdType.body,
          ),
      ],
    );
  }
}

/// A ranking, or the reason there isn't one.
///
/// Master spec section 24: *"do not show unreliable rankings before enough
/// sample exists"* and *"sample-size rule must be visible."* The note replaces
/// the figure, not the row, so the seller learns why the app is staying quiet
/// rather than assuming it had nothing to say.
class _Ranking extends StatelessWidget {
  const _Ranking({
    required this.title,
    required this.entry,
    this.note,
    this.isRate = false,
  });

  final String title;
  final Object? entry;
  final String? note;
  final bool isRate;

  @override
  Widget build(BuildContext context) {
    final parsed = RankedEntry.tryParse(entry);

    return Padding(
      padding: const EdgeInsets.only(bottom: EcomsbdSpacing.xs),
      child: GlassListRow(
        title: title,
        subtitle:
            parsed?.label ?? (note ?? context.tr('common.notEnoughDataYet')),
        trailing: parsed == null
            ? StatusChip(
                label: context.tr('common.noRankYet'),
                tone: Tone.neutral,
              )
            : Text(
                isRate
                    ? '${(parsed.value / 100).toStringAsFixed(1)}%'
                    : Money(parsed.value).formatCompact(),
                style: EcomsbdType.money,
              ),
      ),
    );
  }
}
