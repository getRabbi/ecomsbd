import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../core/money.dart';
import '../../data/market/analytics.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../../widgets/brand/ecoms_refresh.dart';

/// Seller Analytics on the phone (ANALYTICS_PROMPT A-4): the short answer, KPI cards two
/// per row, the main chart, creator cards (tap → the creator panel), and where and when
/// buyers order. Charts are drawn with [CustomPainter]; every number comes from the API.
class SellerAnalyticsScreen extends ConsumerStatefulWidget {
  const SellerAnalyticsScreen({super.key, this.listingId});

  final String? listingId;

  @override
  ConsumerState<SellerAnalyticsScreen> createState() =>
      _SellerAnalyticsScreenState();
}

class _SellerAnalyticsScreenState extends ConsumerState<SellerAnalyticsScreen> {
  int _days = 30;
  String _metric = 'orders';
  String _split = 'platform';

  String _money(int paisa) => Money(paisa).format();
  String _pct(int? bps) => bps == null ? '—' : '${(bps / 100).round()}%';

  @override
  Widget build(BuildContext context) {
    final report = ref.watch(
      analyticsReportProvider((_days, widget.listingId)),
    );
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('an.title'))),
      body: EcomsRefresh(
        onRefresh: () async =>
            ref.invalidate(analyticsReportProvider((_days, widget.listingId))),
        child: ListView(
          key: const ValueKey<String>('seller-analytics'),
          padding: const EdgeInsets.all(EcomsbdSpacing.page),
          children: <Widget>[
            Text(
              context.tr('an.subtitle'),
              style: Theme.of(context).textTheme.bodySmall,
            ),
            const SizedBox(height: EcomsbdSpacing.sm),
            Wrap(
              spacing: 6,
              children: <Widget>[
                for (final days in analyticsPeriods)
                  ChoiceChip(
                    label: Text(
                      context.tr('an.period', <String, Object?>{'n': days}),
                    ),
                    selected: _days == days,
                    onSelected: (_) => setState(() => _days = days),
                  ),
              ],
            ),
            const SizedBox(height: EcomsbdSpacing.md),
            report.when(
              data: (data) =>
                  data.empty ? const _Empty() : _body(context, data),
              loading: () => const Padding(
                padding: EdgeInsets.all(EcomsbdSpacing.lg),
                child: Center(child: EcomsLogoLoader(size: 72)),
              ),
              error: (error, _) => GlassCard(
                child: EmptyState(
                  icon: Icons.insights_outlined,
                  title: context.tr('mkt.loadFailed'),
                  message: error is ApiError ? error.displayMessage : '$error',
                  actionLabel: context.tr('common.retry'),
                  onAction: () => ref.invalidate(
                    analyticsReportProvider((_days, widget.listingId)),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _body(BuildContext context, AnalyticsReport data) {
    final c = data.current;
    String change(String key) {
      final ch = data.change(key);
      if (ch['new'] == true) return context.tr('an.change.new');
      final points = (ch['points'] as num?)?.toInt();
      if (points != null && points != 0) {
        return context.tr('an.change.pts', <String, Object?>{
          'sign': points > 0 ? '+' : '−',
          'n': points.abs(),
        });
      }
      final pct = (ch['pct'] as num?)?.toInt();
      if (pct == null || pct == 0) return '';
      return '${pct > 0 ? '+' : '−'}${pct.abs()}%';
    }

    Color? tone(String key) {
      final good = data.change(key)['good'];
      if (good == null) return null;
      return good == true ? EcomsbdColors.green : EcomsbdColors.red;
    }

    final kpis = <(String, String, String?)>[
      ('sales_paisa', _money(c.salesPaisa), null),
      (
        'delivered',
        '${c.delivered}',
        c.onWay > 0
            ? context.tr('an.kpi.onWay', <String, Object?>{'n': c.onWay})
            : null,
      ),
      (
        'delivery_rate_bps',
        _pct(c.rateBps),
        data.otherOrdersRateBps == null
            ? null
            : context.tr('an.kpi.other', <String, Object?>{
                'pct': _pct(data.otherOrdersRateBps),
              }),
      ),
      (
        'commission_paisa',
        _money(c.commissionPaisa),
        c.commissionPaisa > 0
            ? context.tr('an.kpi.paidDue', <String, Object?>{
                'paid': _money(c.commissionPaidPaisa),
                'due': _money(c.commissionDuePaisa),
              })
            : null,
      ),
      (
        'back_per_taka_x100',
        c.backX100 == null ? '—' : '৳${(c.backX100! / 100).toStringAsFixed(2)}',
        null,
      ),
      (
        'cost_per_delivered_paisa',
        c.costPerDeliveredPaisa == null
            ? '—'
            : _money(c.costPerDeliveredPaisa!),
        null,
      ),
    ];

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        _ShortAnswer(data: data),
        const SizedBox(height: EcomsbdSpacing.md),
        // A5 on the phone: KPI cards, two per row.
        LayoutBuilder(
          builder: (context, box) {
            final width = (box.maxWidth - EcomsbdSpacing.sm) / 2;
            return Wrap(
              spacing: EcomsbdSpacing.sm,
              runSpacing: EcomsbdSpacing.sm,
              children: <Widget>[
                for (final (key, value, note) in kpis)
                  SizedBox(
                    width: width,
                    child: GlassCard(
                      key: ValueKey<String>('kpi-$key'),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: <Widget>[
                          Text(
                            context.tr('an.kpi.$key'),
                            style: Theme.of(context).textTheme.labelSmall,
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                          ),
                          const SizedBox(height: 4),
                          FittedBox(
                            fit: BoxFit.scaleDown,
                            alignment: AlignmentDirectional.centerStart,
                            child: Text(
                              value,
                              style: Theme.of(context).textTheme.titleLarge,
                            ),
                          ),
                          if (change(key).isNotEmpty)
                            Text(
                              change(key),
                              style: TextStyle(color: tone(key), fontSize: 12),
                            ),
                          if (note != null)
                            Text(
                              note,
                              style: Theme.of(context).textTheme.bodySmall,
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                            ),
                        ],
                      ),
                    ),
                  ),
              ],
            );
          },
        ),
        const SizedBox(height: EcomsbdSpacing.md),
        GlassCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Wrap(
                spacing: 6,
                children: <Widget>[
                  for (final m in const <String>[
                    'orders',
                    'sales',
                    'commission',
                  ])
                    ChoiceChip(
                      label: Text(context.tr('an.chart.$m')),
                      selected: _metric == m,
                      onSelected: (_) => setState(() => _metric = m),
                    ),
                ],
              ),
              const SizedBox(height: EcomsbdSpacing.sm),
              Semantics(
                label: context.tr('an.chart.$_metric'),
                child: SizedBox(
                  height: 160,
                  width: double.infinity,
                  child: CustomPaint(
                    painter: BarsPainter(<List<(double, Color)>>[
                      for (final p in data.series)
                        _metric == 'orders'
                            ? <(double, Color)>[
                                (
                                  (p['delivered'] as num? ?? 0).toDouble(),
                                  EcomsbdColors.green,
                                ),
                                (
                                  (p['returned'] as num? ?? 0).toDouble(),
                                  EcomsbdColors.red,
                                ),
                                (
                                  (p['on_way'] as num? ?? 0).toDouble(),
                                  EcomsbdColors.amber,
                                ),
                              ]
                            : <(double, Color)>[
                                (
                                  (p[_metric == 'sales'
                                                  ? 'sales_paisa'
                                                  : 'commission_paisa']
                                              as num? ??
                                          0)
                                      .toDouble(),
                                  EcomsbdColors.orange,
                                ),
                              ],
                    ]),
                  ),
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: EcomsbdSpacing.md),
        Text(
          context.tr('an.creators'),
          style: Theme.of(context).textTheme.titleMedium,
        ),
        const SizedBox(height: EcomsbdSpacing.sm),
        if (data.creators.isEmpty)
          GlassCard(child: Text(context.tr('an.noData')))
        else
          for (final row in data.creators)
            Padding(
              padding: const EdgeInsets.only(bottom: EcomsbdSpacing.sm),
              child: GlassCard(
                key: ValueKey<String>('creator-${row.id}'),
                onTap: () => _panel(context, row),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    Row(
                      children: <Widget>[
                        Expanded(
                          child: Text(
                            row.name,
                            style: Theme.of(context).textTheme.titleSmall,
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                        Chip(label: Text(context.tr('an.q.${row.chip}'))),
                      ],
                    ),
                    Text(
                      '${context.tr('an.col.orders')}: ${row.orders} · '
                      '${context.tr('an.col.delivery_rate_bps')}: ${_pct(row.rateBps)} · '
                      '${context.tr('an.col.sales_paisa')}: ${_money(row.salesPaisa)}',
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ],
                ),
              ),
            ),
        const SizedBox(height: EcomsbdSpacing.md),
        GlassCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(
                context.tr('an.where'),
                style: Theme.of(context).textTheme.titleMedium,
              ),
              Wrap(
                spacing: 6,
                children: <Widget>[
                  for (final s in const <String>[
                    'platform',
                    'method',
                    'district',
                  ])
                    ChoiceChip(
                      label: Text(context.tr('an.tab.$s')),
                      selected: _split == s,
                      onSelected: (_) => setState(() => _split = s),
                    ),
                ],
              ),
              for (final r in data.split(_split))
                ListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  title: Text(_splitName(context, '${r['key']}')),
                  trailing: Text(
                    '${r['orders']}${r['delivery_rate_bps'] == null ? '' : ' · ${_pct((r['delivery_rate_bps'] as num).toInt())}'}',
                  ),
                ),
              if (_split == 'district' && data.districtNote != null)
                Text(
                  context.tr('an.splitNote', data.districtNote),
                  style: Theme.of(context).textTheme.bodySmall,
                ),
            ],
          ),
        ),
        const SizedBox(height: EcomsbdSpacing.md),
        GlassCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(
                context.tr('an.when'),
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const SizedBox(height: EcomsbdSpacing.sm),
              SizedBox(
                height: 150,
                width: double.infinity,
                child: CustomPaint(
                  painter: HeatPainter(data.heatCells, <String>[
                    for (final d in analyticsWeekdays) context.tr('an.wd.$d'),
                  ]),
                ),
              ),
              Text(
                data.heatBest == null
                    ? context.tr('an.whenFew')
                    : context.tr('an.whenBest', <String, Object?>{
                        'weekday': context.tr(
                          'an.wd.${analyticsWeekdays[(data.heatBest!['weekday'] as num).toInt()]}',
                        ),
                        'slot': context.tr(
                          'an.slot.${analyticsSlots[(data.heatBest!['slot'] as num).toInt()]}',
                        ),
                      }),
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ],
          ),
        ),
      ],
    );
  }

  String _splitName(BuildContext context, String key) => switch (_split) {
    'platform' => context.tr('an.pf.$key'),
    'method' => context.tr('an.m.$key'),
    _ => key == 'OTHERS' ? context.tr('an.d.OTHERS') : key,
  };

  Future<void> _panel(BuildContext context, AnalyticsCreator row) =>
      showModalBottomSheet<void>(
        context: context,
        isScrollControlled: true,
        showDragHandle: true,
        builder: (_) => _CreatorPanel(row: row, days: _days),
      );
}

class _ShortAnswer extends StatelessWidget {
  const _ShortAnswer({required this.data});

  final AnalyticsReport data;

  @override
  Widget build(BuildContext context) {
    String text(Map<String, dynamic> i) {
      final params = <String, Object?>{
        ...(i['params'] as Map<String, dynamic>? ?? const <String, dynamic>{}),
      };
      if (i['code'] == 'BEST_TIME') {
        params['weekday'] = context.tr(
          'an.wd.${analyticsWeekdays[(params['weekday'] as num? ?? 0).toInt()]}',
        );
        params['slot'] = context.tr(
          'an.slot.${analyticsSlots[(params['slot'] as num? ?? 0).toInt()]}',
        );
      }
      if (i['code'] == 'CODE_VS_LINK') {
        params['better'] = context.tr('an.by.${params['better']}');
      }
      return context.tr('an.ins.${i['code']}', params);
    }

    return Container(
      key: const ValueKey<String>('short-answer'),
      padding: const EdgeInsets.all(EcomsbdSpacing.md),
      decoration: const BoxDecoration(
        color: EcomsbdColors.navy,
        borderRadius: EcomsbdRadii.card,
      ),
      child: DefaultTextStyle(
        style: const TextStyle(color: Colors.white),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(
              context.tr('an.short'),
              style: const TextStyle(
                fontWeight: FontWeight.w700,
                fontSize: 16,
                color: Colors.white,
              ),
            ),
            const SizedBox(height: 6),
            for (final (n, i) in data.insights.indexed)
              Padding(
                padding: const EdgeInsets.only(bottom: 6),
                child: Text(
                  '${n + 1}. ${text(i)} — ${context.tr('an.ins.${i['code']}.action', <String, Object?>{'days': (i['action'] as Map<String, dynamic>?)?['days'] ?? 90})}',
                ),
              ),
            Text(
              context.tr('an.shortHint'),
              style: const TextStyle(color: Colors.white70, fontSize: 12),
            ),
          ],
        ),
      ),
    );
  }
}

class _CreatorPanel extends ConsumerWidget {
  const _CreatorPanel({required this.row, required this.days});

  final AnalyticsCreator row;
  final int days;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final panel = ref.watch(creatorPanelProvider((row.id, days)));
    return Padding(
      padding: const EdgeInsets.fromLTRB(
        EcomsbdSpacing.page,
        0,
        EcomsbdSpacing.page,
        EcomsbdSpacing.lg,
      ),
      child: panel.when(
        loading: () => const Center(child: EcomsLogoLoader(size: 72)),
        error: (error, _) =>
            Text(error is ApiError ? error.displayMessage : '$error'),
        data: (d) => Column(
          key: const ValueKey<String>('creator-panel'),
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(
              context.tr('an.panel', <String, Object?>{'name': row.name}),
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: EcomsbdSpacing.sm),
            SizedBox(
              height: 100,
              width: double.infinity,
              child: CustomPaint(
                painter: BarsPainter(
                  <List<(double, Color)>>[
                    for (final day in d.daily)
                      <(double, Color)>[
                        (
                          (day['orders'] as num? ?? 0).toDouble(),
                          EcomsbdColors.orange,
                        ),
                      ],
                  ],
                  marks: <bool>[
                    for (final day in d.daily) day['posted'] == true,
                  ],
                ),
              ),
            ),
            Text(
              context.tr('an.panel.posted'),
              style: Theme.of(context).textTheme.bodySmall,
            ),
            if (d.story != null)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(
                  context.tr('an.panel.story', <String, Object?>{
                    ...(d.story!['params'] as Map<String, dynamic>),
                    'platform': context.tr(
                      'an.pf.${(d.story!['params'] as Map<String, dynamic>)['platform']}',
                    ),
                  }),
                  style: const TextStyle(fontWeight: FontWeight.w600),
                ),
              ),
            if (d.districts.isNotEmpty)
              Text(
                '${context.tr('an.panel.districts')}: ${d.districts.map((x) => x['key']).join(', ')}',
              ),
            if (d.methods.isNotEmpty)
              Text(
                '${context.tr('an.panel.how')}: ${d.methods.map((m) => '${context.tr('an.m.${m['key']}')} ${m['orders']}').join(' · ')}',
              ),
          ],
        ),
      ),
    );
  }
}

class _Empty extends StatelessWidget {
  const _Empty();

  @override
  Widget build(BuildContext context) => GlassCard(
    key: const ValueKey<String>('analytics-empty'),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          context.tr('an.empty.title'),
          style: Theme.of(context).textTheme.titleMedium,
        ),
        const SizedBox(height: 6),
        Text(context.tr('an.empty.body')),
        const SizedBox(height: 6),
        for (final step in const <String>[
          'an.empty.step0',
          'an.empty.step1',
          'an.empty.step2',
        ])
          ListTile(
            dense: true,
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.radio_button_unchecked, size: 18),
            title: Text(context.tr(step)),
          ),
      ],
    ),
  );
}

/// Stacked bars, one per point; [marks] draws ▲ under the bars that had a post.
class BarsPainter extends CustomPainter {
  BarsPainter(this.bars, {this.marks});

  final List<List<(double, Color)>> bars;
  final List<bool>? marks;

  @override
  void paint(Canvas canvas, Size size) {
    if (bars.isEmpty) return;
    final bottom = size.height - (marks == null ? 2 : 12);
    final max = math.max(
      1,
      bars.map((b) => b.fold<double>(0, (s, p) => s + p.$1)).reduce(math.max),
    );
    final slot = size.width / bars.length;
    final width = math.max(2.0, slot * 0.7);
    canvas.drawLine(
      Offset(0, bottom),
      Offset(size.width, bottom),
      Paint()..color = EcomsbdColors.stroke,
    );
    for (var i = 0; i < bars.length; i++) {
      var y = bottom;
      final x = i * slot + (slot - width) / 2;
      for (final (value, color) in bars[i]) {
        if (value <= 0) continue;
        final h = value / max * (bottom - 4);
        canvas.drawRRect(
          RRect.fromRectAndRadius(
            Rect.fromLTWH(x, y - h, width, h),
            const Radius.circular(2),
          ),
          Paint()..color = color,
        );
        y -= h;
      }
      if (marks != null && i < marks!.length && marks![i]) {
        final path = Path()
          ..moveTo(x + width / 2, size.height - 9)
          ..lineTo(x + width / 2 - 4, size.height - 2)
          ..lineTo(x + width / 2 + 4, size.height - 2)
          ..close();
        canvas.drawPath(path, Paint()..color = EcomsbdColors.amber);
      }
    }
  }

  @override
  bool shouldRepaint(BarsPainter old) => old.bars != bars || old.marks != marks;
}

/// A11: 7 days (Saturday first) × 5 slots.
class HeatPainter extends CustomPainter {
  HeatPainter(this.cells, this.days);

  final List<List<int>> cells;
  final List<String> days;

  @override
  void paint(Canvas canvas, Size size) {
    if (cells.isEmpty) return;
    const top = 16.0;
    final max = math.max(1, cells.expand((r) => r).fold<int>(0, math.max));
    final cw = size.width / 7;
    final ch = (size.height - top) / cells.length;
    for (var c = 0; c < 7 && c < days.length; c++) {
      final label = TextPainter(
        text: TextSpan(
          text: days[c],
          style: const TextStyle(fontSize: 10, color: EcomsbdColors.muted),
        ),
        textDirection: TextDirection.ltr,
      )..layout(maxWidth: cw);
      label.paint(canvas, Offset(c * cw + (cw - label.width) / 2, 0));
    }
    for (var r = 0; r < cells.length; r++) {
      for (var c = 0; c < cells[r].length && c < 7; c++) {
        final n = cells[r][c];
        final opacity = n == 0 ? 0.04 : 0.12 + 0.78 * n / max;
        canvas.drawRRect(
          RRect.fromRectAndRadius(
            Rect.fromLTWH(c * cw + 2, top + r * ch + 2, cw - 4, ch - 4),
            const Radius.circular(4),
          ),
          Paint()..color = EcomsbdColors.orange.withValues(alpha: opacity),
        );
      }
    }
  }

  @override
  bool shouldRepaint(HeatPainter old) => old.cells != cells;
}
