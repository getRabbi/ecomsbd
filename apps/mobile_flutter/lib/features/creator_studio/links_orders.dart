import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../core/money.dart' show groupBd;
import '../../data/market/deals.dart';
import '../../data/market/earnings_series.dart';
import '../../data/market/money.dart' show moneySummaryProvider;
import '../../l10n/app_strings.dart';
import '../market_money/dispute_sheet.dart';
import '../market_v2/mv_ui.dart';
import 'studio_page.dart';

/// Links and orders (`PhoneOrders`): clicks, orders and deliveries, each link with its copy
/// button, each order with where its money stands, and the way to report a missing one.
class LinksOrdersView extends ConsumerWidget {
  const LinksOrdersView({required this.onFindWork, super.key});

  final VoidCallback onFindWork;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final links = ref.watch(earningsLinksProvider);
    final view = links.valueOrNull;
    final orders = ref.watch(attributedOrdersProvider);
    final rows = orders.valueOrNull ?? const <AttributedOrder>[];
    final disputes =
        ref.watch(moneySummaryProvider).valueOrNull?.disputesEnabled ?? false;
    return MvColumn(
      children: <Widget>[
        if (links.hasError)
          MvError(
            links.error!,
            onRetry: () => ref.invalidate(earningsLinksProvider),
          )
        else if (!links.hasValue)
          const MvWait(height: 220),
        if (view != null && view.items.isNotEmpty) _Funnel(view),
        if (view != null)
          MvPanel(
            key: const ValueKey<String>('studio-links'),
            gap: 6,
            children: <Widget>[
              MvHead(context.tr('se.links')),
              if (view.items.isEmpty)
                StudioNothing(
                  context.tr('se.linksNone'),
                  hint: context.tr('se.linksNoneHint'),
                  action: MvButton.main(
                    context.tr('se.findProduct'),
                    onPressed: onFindWork,
                  ),
                )
              else
                StudioRows(
                  children: <Widget>[
                    for (final row in view.items) _LinkLine(row),
                  ],
                ),
            ],
          ),
        if (orders.hasError)
          MvError(
            orders.error!,
            onRetry: () => ref.invalidate(attributedOrdersProvider),
          )
        else if (orders.hasValue)
          MvPanel(
            key: const ValueKey<String>('studio-orders'),
            gap: 6,
            children: <Widget>[
              MvHead(context.tr('se.orders')),
              if (rows.isEmpty)
                Text(context.tr('earn.ordersEmpty'), style: mvSoft)
              else
                StudioRows(
                  children: <Widget>[
                    for (final order in rows.take(30))
                      _OrderLine(order, disputes: disputes),
                  ],
                ),
            ],
          ),
        const _Claim(),
      ],
    );
  }
}

class _Funnel extends StatelessWidget {
  const _Funnel(this.view);

  final LinksView view;

  @override
  Widget build(BuildContext context) {
    final parts = <(String, int, Color)>[
      ('delivered', view.delivered, commissionColor),
      ('way', view.onTheWay, const Color(0xFFE0A23A)),
      ('returned', view.returned, const Color(0xFFB4BAC8)),
    ].where((part) => part.$2 > 0).toList();
    return MvPanel(
      children: <Widget>[
        MvNumbers(<(String, String)>[
          (
            view.clicks == null
                ? '–'
                : context.digits(groupBd('${view.clicks}')),
            context.tr('se.clicks'),
          ),
          (context.digits(view.orders), context.tr('se.orders')),
          (context.digits(view.delivered), context.tr('se.deliveredHead')),
        ]),
        if (parts.isNotEmpty) ...<Widget>[
          ExcludeSemantics(
            child: ClipRRect(
              borderRadius: BorderRadius.circular(5),
              child: SizedBox(
                height: 10,
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: <Widget>[
                    for (final (i, part) in parts.indexed) ...<Widget>[
                      if (i > 0) const SizedBox(width: 2),
                      Expanded(
                        flex: part.$2,
                        child: ColoredBox(color: part.$3),
                      ),
                    ],
                  ],
                ),
              ),
            ),
          ),
          Wrap(
            spacing: 14,
            runSpacing: 4,
            children: <Widget>[
              for (final part in parts)
                Row(
                  mainAxisSize: MainAxisSize.min,
                  children: <Widget>[
                    Container(
                      width: 9,
                      height: 9,
                      decoration: BoxDecoration(
                        color: part.$3,
                        borderRadius: BorderRadius.circular(3),
                      ),
                    ),
                    const SizedBox(width: 6),
                    Text(
                      context.mv('se.k.${part.$1}', <String, Object?>{
                        'n': part.$2,
                      }),
                      style: mvSoft,
                    ),
                  ],
                ),
            ],
          ),
        ],
      ],
    );
  }
}

class _LinkLine extends StatelessWidget {
  const _LinkLine(this.row);

  final LinkRow row;

  @override
  Widget build(BuildContext context) {
    final name = row.title(bangla: context.bangla);
    final link = row.link;
    return MvLine(
      lead: MvThumb(name: name, url: row.imageUrl, size: 48),
      title: name,
      sub: <String>[
        row.clicks == null
            ? context.mv('se.linkLineShort', <String, Object?>{
                'orders': row.orders,
                'delivered': row.delivered,
              })
            : context.mv('se.linkLine', <String, Object?>{
                'clicks': context.digits(groupBd('${row.clicks}')),
                'orders': row.orders,
                'delivered': row.delivered,
              }),
        context.taka(row.earnedPaisa),
      ].join(' · '),
      action: link == null
          ? null
          : Semantics(
              label: context.tr('se.copyName', <String, Object?>{'name': name}),
              excludeSemantics: true,
              button: true,
              child: MvButton(
                context.tr('se.copy'),
                key: ValueKey<String>('copy-${row.id}'),
                onPressed: () async {
                  final done = context.tr('se.copied');
                  await Clipboard.setData(ClipboardData(text: link));
                  if (context.mounted) mvToast(context, done);
                },
              ),
            ),
    );
  }
}

class _OrderLine extends StatelessWidget {
  const _OrderLine(this.order, {required this.disputes});

  final AttributedOrder order;
  final bool disputes;

  (String, PillTone) _money(BuildContext context) => switch (order.state) {
    'EARNED' => (
      order.holdUntil == null
          ? context.tr('se.st.on_hold.plain')
          : context.mv('se.m.hold', <String, Object?>{
              'date': context.shortDate(order.holdUntil!),
            }),
      PillTone.wait,
    ),
    'RELEASABLE' || 'STATEMENTED' => (context.tr('se.m.due'), PillTone.brand),
    'RELEASED' || 'PAID_OUT' => (context.tr('se.m.available'), PillTone.good),
    'SETTLED' => (context.tr('se.m.paid'), PillTone.good),
    'VOID' => (context.tr('se.m.void'), PillTone.plain),
    _ => (context.tr('se.m.estimate'), PillTone.plain),
  };

  @override
  Widget build(BuildContext context) {
    final (words, tone) = _money(context);
    final commission = order.commissionId;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Expanded(
              child: Text(
                order.items.isEmpty
                    ? order.orderNumber
                    : order.items.join(', '),
                style: mvStrong,
              ),
            ),
            const SizedBox(width: 10),
            Text(context.taka(order.netPaisa), style: mvStrong),
          ],
        ),
        const SizedBox(height: 4),
        Wrap(
          spacing: 8,
          runSpacing: 4,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: <Widget>[
            StudioPill(words, tone: tone),
            Text(
              <String>[order.orderNumber, ?order.district].join(' · '),
              style: mvSoft,
            ),
            // A dispute can start from every row with money.
            if (disputes && commission != null)
              MvLink(
                context.tr('dispute.open'),
                key: ValueKey<String>('dispute-${order.id}'),
                onPressed: () => unawaited(
                  showDisputeSheet(context, commissionId: commission),
                ),
              ),
          ],
        ),
      ],
    );
  }
}

/// "An order is missing? Tell us": the deal it came through and the shop's order number.
class _Claim extends ConsumerStatefulWidget {
  const _Claim();

  @override
  ConsumerState<_Claim> createState() => _ClaimState();
}

class _ClaimState extends ConsumerState<_Claim> {
  final TextEditingController _number = TextEditingController();
  String? _contract;
  String? _message;
  bool _open = false;
  bool _busy = false;

  @override
  void dispose() {
    _number.dispose();
    super.dispose();
  }

  Future<void> _send(String contract) async {
    if (_number.text.trim().length < 3) return;
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      await ref
          .read(earningsRepositoryProvider)
          .claim(contractId: contract, orderNumber: _number.text.trim());
      _number.clear();
      if (mounted) setState(() => _message = context.tr('earn.claim.sent'));
    } on ApiError catch (error) {
      if (mounted) setState(() => _message = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final contracts =
        ref.watch(contractsProvider).valueOrNull ?? const <Contract>[];
    if (contracts.isEmpty) return const SizedBox.shrink();
    final contract = _contract ?? contracts.first.id;
    return MvPanel(
      children: <Widget>[
        MvHead(
          context.tr('se.claimMissing'),
          sub: context.tr('earn.claim.hint'),
        ),
        if (!_open)
          MvButton(
            context.tr('earn.claim.title'),
            key: const ValueKey<String>('claim-open'),
            onPressed: () => setState(() => _open = true),
          )
        else ...<Widget>[
          DropdownButton<String>(
            isExpanded: true,
            value: contract,
            items: <DropdownMenuItem<String>>[
              for (final item in contracts)
                DropdownMenuItem<String>(
                  value: item.id,
                  child: Text(
                    '${item.title(bangla: context.bangla)} · ${item.counterpart.name}',
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
            ],
            onChanged: (value) => setState(() => _contract = value),
          ),
          StudioField(
            name: context.tr('earn.claim.number'),
            controller: _number,
            maxLength: 40,
          ),
          if (_message != null)
            Semantics(liveRegion: true, child: Text(_message!, style: mvSoft)),
          MvButton.main(
            context.tr('earn.claim.send'),
            key: const ValueKey<String>('claim-send'),
            onPressed: _busy ? null : () => unawaited(_send(contract)),
          ),
        ],
      ],
    );
  }
}
