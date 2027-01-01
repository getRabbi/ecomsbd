import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/market/analytics.dart';
import '../../data/market/market_v2.dart' show Json, jsonMap, jsonRows;
import '../../data/seller/analytics.dart';
import '../../data/seller/jobs.dart' show sellerProductsProvider;
import '../../design/tokens.dart';
import '../market_seller/listing_screen.dart';
import '../market_v2/mv_ui.dart';
import 'chats_screen.dart';
import 'seller_chart.dart';
import 'seller_go.dart';
import 'seller_ui.dart';

const Map<String, SlPillTone> _chipTone = <String, SlPillTone>{
  'STAR': SlPillTone.good,
  'PROMISING': SlPillTone.good,
  'CHECK_RETURNS': SlPillTone.wait,
};

String _first(String name) => name.trim().split(RegExp(r'\s+')).first;

extension on BuildContext {
  /// Whole percent in the reader's digits; a dash when there is nothing to divide.
  String rate(Object? bps) =>
      bps is num ? '${digits((bps / 100).round())}%' : mv('s.an.none');

  String back(Object? x100) => x100 is num
      ? '৳${digits((x100 / 100).toStringAsFixed(2))}'
      : mv('s.an.none');

  String dayOf(String day) {
    final at = DateTime.tryParse('${day}T00:00:00+06:00');
    return at == null ? '' : shortDate(at);
  }

  /// How a sum moved, and whether that is good news.
  ({String text, Color color}) moved(
    int now,
    int before, {
    bool plain = false,
  }) {
    final change = movedPct(now, before);
    if (change == null || change == 0) {
      return (
        text: mv(change == null ? 's.an.noBefore' : 's.an.same'),
        color: slSoft,
      );
    }
    return (
      text: mv(change > 0 ? 's.an.up' : 's.an.down', <String, Object?>{
        'pct': digits(change.abs()),
      }),
      color: plain
          ? slSoft
          : change > 0
          ? EcomsbdColors.goodInk
          : badInk,
    );
  }
}

/// What creators bring the shop (`PhoneAnalytics`).
class SellerAnalyticsPage extends ConsumerStatefulWidget {
  const SellerAnalyticsPage({this.listingId, super.key});

  /// Only this product.
  final String? listingId;

  @override
  ConsumerState<SellerAnalyticsPage> createState() =>
      _SellerAnalyticsPageState();
}

class _SellerAnalyticsPageState extends ConsumerState<SellerAnalyticsPage> {
  int _days = 30;
  late String? _listing = widget.listingId;
  String _metric = 'sales';
  String _view = 'total';

  @override
  Widget build(BuildContext context) {
    final provider = analyticsReportProvider((_days, _listing));
    final answer = ref.watch(provider);
    final data = answer.valueOrNull;
    final products = ref.watch(sellerProductsProvider).valueOrNull;
    return SellerPage(
      key: const ValueKey<String>('seller-analytics'),
      title: context.mv('an.title'),
      onRefresh: () => ref.refresh(provider.future),
      children: <Widget>[
        SlSegments(
          key: const ValueKey<String>('analytics-days'),
          items: <(String, String)>[
            for (final days in salesPeriods)
              (
                '$days',
                context.mv('s.an.days', <String, Object?>{
                  'n': context.digits(days),
                }),
              ),
          ],
          at: '$_days',
          onTap: (days) => setState(() => _days = int.parse(days)),
        ),
        if ((products?.length ?? 0) > 1)
          SlSelect(
            name: context.mv('s.an.product'),
            value: _listing ?? '',
            items: <(String, String)>[
              ('', context.mv('s.an.all')),
              for (final one in products!)
                (
                  one['id'] as String? ?? '',
                  context.bangla && one['title_bn'] is String
                      ? one['title_bn'] as String
                      : one['title_en'] as String? ?? '',
                ),
            ],
            onChanged: (id) =>
                setState(() => _listing = id.isEmpty ? null : id),
          ),
        if (data == null && answer.hasError)
          MvError(answer.error!, onRetry: () => ref.invalidate(provider))
        else if (data == null) ...const <Widget>[
          MvWait(height: 330),
          MvWait(height: 160),
        ] else if (data.empty)
          SlCard(
            key: const ValueKey<String>('analytics-empty'),
            children: <Widget>[
              SlNothing(
                context.mv('s.an.first'),
                hint: context.mv('s.an.firstBody'),
                action: SlButton.main(
                  context.mv(
                    products?.isEmpty ?? true ? 's.an.post' : 's.an.find',
                  ),
                  onPressed: () => products?.isEmpty ?? true
                      ? openPost(context)
                      : goTo(context, ref, 'creators'),
                ),
              ),
            ],
          )
        else
          ..._report(context, data),
      ],
    );
  }

  List<Widget> _report(BuildContext context, AnalyticsReport data) => <Widget>[
    _chart(context, data),
    _tiles(context, data),
    _Funnel(data),
    for (final card in salesCards(data))
      ?_card(context, card.insight, card.creator, data),
    SlCard(
      title: context.mv('s.an.creators'),
      children: <Widget>[
        if (data.creators.isEmpty)
          Text(context.mv('s.an.noOrders'), style: slHint)
        else
          SlRows(
            children: <Widget>[
              for (final row in data.creators)
                SlLine(
                  key: ValueKey<String>('sold-${row.id}'),
                  lead: MvFace(
                    name: row.name,
                    url: row.json['avatar_url'] as String?,
                    size: 42,
                  ),
                  title: row.name,
                  sub: context.mv('s.an.line', <String, Object?>{
                    'count': context.digits(row.delivered),
                    'pct': context.rate(row.rateBps),
                  }),
                  sum: context.taka(row.salesPaisa),
                  sumSub: context.mv('s.an.lineFee', <String, Object?>{
                    'sum': context.taka(row.commissionPaisa),
                  }),
                  onTap: () => unawaited(
                    openSeller<void>(context, _CreatorSales(row, days: _days)),
                  ),
                ),
            ],
          ),
      ],
    ),
    _When(data),
    _Split(
      title: context.mv('s.an.where'),
      rows: jsonRows(jsonMap(data.json['splits'])['district']),
      name: (key) => key == 'OTHERS' ? context.mv('s.an.elsewhere') : key,
      note: switch (data.districtNote) {
        final Json note => context.mv('s.an.advance', <String, Object?>{
          'place': note['district'],
          'pct': context.digits(note['rate_pct']),
        }),
        null => null,
      },
    ),
    _More(data),
  ];

  /// The chosen number: its sum, the change, and the days behind it.
  Widget _chart(BuildContext context, AnalyticsReport data) {
    final total = metricOf(data.now, _metric);
    final note = context.moved(
      total,
      metricOf(data.before, _metric),
      plain: _metric == 'commission',
    );
    final title = context.mv('s.an.last', <String, Object?>{
      'what': context.mv('s.an.$_metric'),
      'n': context.digits(_days),
    });
    final weekly = _days == 90;
    String name(String day) => weekly
        ? context.mv('s.an.weekOf', <String, Object?>{
            'day': context.dayOf(day),
          })
        : context.dayOf(day);
    return SlCard(
      key: const ValueKey<String>('analytics-chart'),
      children: <Widget>[
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(title, style: slHint),
            Text(
              _say(context, _metric, total),
              style: slStrong.copyWith(fontSize: 30, height: 1.2),
            ),
            Text(
              note.text,
              style: slStrong.copyWith(fontSize: 14, color: note.color),
            ),
          ],
        ),
        // A server that does not know the days yet: the numbers without a chart.
        if (data.days.isNotEmpty) ...<Widget>[
          SlSegments(
            key: const ValueKey<String>('analytics-view'),
            items: <(String, String)>[
              for (final view in salesViews)
                (
                  view,
                  context.mv(
                    view == 'bars'
                        ? (weekly ? 's.an.weekly' : 's.an.daily')
                        : 's.an.$view',
                  ),
                ),
            ],
            at: _view,
            onTap: (view) => setState(() => _view = view),
          ),
          if (_view == 'table')
            SlRows(
              children: <Widget>[
                for (final day in stepsOf(data.days, _days).reversed)
                  SlLine(
                    title: name(day.day),
                    sub: context.mv('s.an.cell', <String, Object?>{
                      'n': context.digits(day.orders),
                    }),
                    sum: context.taka(day.sales),
                    sumSub: context.mv('s.an.lineFee', <String, Object?>{
                      'sum': context.taka(day.commission),
                    }),
                  ),
              ],
            )
          else ...<Widget>[
            SalesChart(
              key: ValueKey<String>('chart-$_days-$_metric-$_view-$_listing'),
              points: salesPoints(
                data,
                _days,
                _metric,
                total: _view == 'total',
              ),
              bars: _view == 'bars',
              money: _metric != 'orders',
              label: title,
              name: name,
              short: context.dayOf,
              say: (value) => _say(context, _metric, value),
            ),
            if (_view == 'total')
              Wrap(
                spacing: 16,
                runSpacing: 6,
                children: <Widget>[
                  _key(context, 's.an.now', slMain),
                  _key(context, 's.an.before', _SalesKey.before),
                ],
              ),
          ],
        ],
      ],
    );
  }

  Widget _key(BuildContext context, String key, Color color) => Row(
    mainAxisSize: MainAxisSize.min,
    spacing: 7,
    children: <Widget>[
      Container(width: 16, height: 3, color: color),
      Text(context.mv(key), style: slHint),
    ],
  );

  String _say(BuildContext context, String metric, int value) =>
      metric == 'orders' ? context.digits(value) : context.taka(value);

  /// The other four numbers. Orders, sales and commission go into the chart on a tap.
  Widget _tiles(BuildContext context, AnalyticsReport data) {
    final now = data.now;
    final tiles = <Widget>[
      for (final metric in salesMetrics)
        if (metric != _metric)
          _Tile(
            key: ValueKey<String>('an-$metric'),
            name: context.mv('s.an.$metric'),
            value: _say(context, metric, metricOf(now, metric)),
            note: context.moved(
              metricOf(now, metric),
              metricOf(data.before, metric),
              plain: metric == 'commission',
            ),
            onTap: () => setState(() => _metric = metric),
          ),
      _Tile(
        name: context.mv('s.an.arrived'),
        value: context.rate(now['delivery_rate_bps']),
        note: (
          text: data.otherOrdersRateBps == null
              ? context.mv('s.an.backN', <String, Object?>{
                  'n': context.digits(data.current.returned),
                })
              : context.mv('s.an.other', <String, Object?>{
                  'pct': context.rate(data.otherOrdersRateBps),
                }),
          color: slSoft,
        ),
      ),
      _Tile(
        name: context.mv('s.an.per'),
        value: context.back(now['back_per_taka_x100']),
        note: (text: context.mv('s.an.perHint'), color: slSoft),
      ),
    ];
    // Two beside each other; one under the other when the letters are large.
    final wide = MediaQuery.textScalerOf(context).scale(10) <= 11.6;
    return Column(
      spacing: 10,
      children: <Widget>[
        for (var i = 0; i < tiles.length; i += wide ? 2 : 1)
          wide
              ? IntrinsicHeight(
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    spacing: 10,
                    children: <Widget>[
                      Expanded(child: tiles[i]),
                      Expanded(child: tiles[i + 1]),
                    ],
                  ),
                )
              : SizedBox(width: double.infinity, child: tiles[i]),
      ],
    );
  }

  /// One thing the orders really say, and one thing to do about it.
  Widget? _card(
    BuildContext context,
    Json insight,
    AnalyticsCreator? creator,
    AnalyticsReport data,
  ) {
    final p = jsonMap(insight['params']);
    final name = _first(creator?.name ?? '${p['creator'] ?? ''}');
    final handle = creator?.json['handle'] as String?;
    String n(String key) => context.digits((p[key] as num?)?.toInt() ?? 0);
    void find() => goTo(context, ref, 'creators');
    void page() => handle == null ? find() : openCreator(context, handle);
    void chat() => handle == null
        ? unawaited(openSeller<void>(context, const ChatsScreen()))
        : openChatWith(context, handle);
    final (String, String, String, VoidCallback)? card =
        switch (insight['code']) {
          'TOO_FEW' => (
            context.mv('s.an.few', <String, Object?>{'n': n('orders')}),
            context.mv('s.an.fewBody'),
            context.mv(_days == 90 ? 's.an.find' : 's.an.see90'),
            _days == 90 ? find : () => setState(() => _days = 90),
          ),
          'TOP_SHARE' => (
            context.mv('s.an.top', <String, Object?>{'name': name}),
            context.mv('s.an.topBody', <String, Object?>{
              'pct': n('share_pct'),
              'count': context.digits(creator?.delivered ?? 0),
              'n': context.digits(creator?.delivered ?? 0),
            }),
            context.mv('s.an.topDo', <String, Object?>{'name': name}),
            page,
          ),
          'CREATOR_CHECK' when creator != null => (
            context.mv('s.an.check', <String, Object?>{
              'name': name,
              'back': context.digits(creator.returned),
              'n': context.digits(_int(creator.json['finished'])),
            }),
            <String>[
              ?_others(context, data, creator),
              context.mv('s.an.checkBody'),
            ].join(' '),
            context.mv('s.an.message', <String, Object?>{'name': name}),
            chat,
          ),
          'CREATOR_QUIET' => (
            context.mv('s.an.quiet', <String, Object?>{
              'name': name,
              'n': n('days'),
            }),
            context.mv('s.an.quietBody'),
            context.mv('s.an.message', <String, Object?>{'name': name}),
            chat,
          ),
          'RISING' => (
            context.mv('s.an.rising', <String, Object?>{
              'name': name,
              'pct': n('pct'),
            }),
            context.mv('s.an.risingBody'),
            context.mv('s.an.topDo', <String, Object?>{'name': name}),
            page,
          ),
          'CODE_VS_LINK' => (
            context.mv(p['better'] == 'CODE' ? 's.an.code' : 's.an.link'),
            context.mv('s.an.codeBody', <String, Object?>{
              'code': n('code_rate_pct'),
              'link': n('link_rate_pct'),
            }),
            context.mv('s.an.tell'),
            () => unawaited(openSeller<void>(context, const ChatsScreen())),
          ),
          'DISTRICT_RETURNS' => (
            context.mv('s.an.district', <String, Object?>{
              'place': '${p['district'] ?? ''}',
              'pct': n('rate_pct'),
            }),
            context.mv('s.an.districtBody', <String, Object?>{
              'pct': n('average_pct'),
            }),
            context.mv('s.an.orders'),
            () => goTo(context, ref, 'sellerOrders:returned'),
          ),
          _ => null,
        };
    if (card == null) return null;
    final (title, body, act, go) = card;
    return SlCard(
      key: ValueKey<String>('says-${insight['code']}'),
      children: <Widget>[
        SlLine(
          lead: creator == null
              ? const SlMark(Icons.insights_rounded)
              : MvFace(
                  name: creator.name,
                  url: creator.json['avatar_url'] as String?,
                  size: 44,
                ),
          title: title,
          sub: body,
        ),
        SlLink(act, onPressed: go),
      ],
    );
  }

  /// What came back of the other creators' finished parcels, to compare one with.
  String? _others(
    BuildContext context,
    AnalyticsReport data,
    AnalyticsCreator creator,
  ) {
    var back = 0;
    var finished = 0;
    for (final row in data.creators) {
      if (row.id == creator.id) continue;
      back += row.returned;
      finished += _int(row.json['finished']);
    }
    return finished == 0
        ? null
        : context.mv('s.an.checkRest', <String, Object?>{
            'back': context.digits(back),
            'all': context.digits(finished),
          });
  }
}

int _int(Object? value) => (value as num?)?.toInt() ?? 0;

abstract final class _SalesKey {
  static const Color before = Color(0xFF8A91A1);
}

class _Tile extends StatelessWidget {
  const _Tile({
    required this.name,
    required this.value,
    required this.note,
    this.onTap,
    super.key,
  });

  final String name;
  final String value;
  final ({String text, Color color}) note;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    button: onTap != null,
    child: Material(
      color: Colors.white,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: const BorderSide(color: slLine),
      ),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(name, style: slHint),
              Text(value, style: slStrong.copyWith(fontSize: 22)),
              Text(note.text, style: slHint.copyWith(color: note.color)),
            ],
          ),
        ),
      ),
    ),
  );
}

/// A name, a number and its bar.
class _BarLine extends StatelessWidget {
  const _BarLine({
    required this.name,
    required this.value,
    required this.share,
    this.note,
    this.good = false,
  });

  final String name;
  final String value;
  final double share;
  final String? note;
  final bool good;

  @override
  Widget build(BuildContext context) => MergeSemantics(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Row(
          spacing: 10,
          children: <Widget>[
            Expanded(child: Text(name, style: slText)),
            Text(value, style: slStrong),
          ],
        ),
        const SizedBox(height: 5),
        // The number above says it; the bar is only for the eye.
        ExcludeSemantics(
          child: ClipRRect(
            borderRadius: BorderRadius.circular(4),
            child: LinearProgressIndicator(
              value: share,
              minHeight: 8,
              color: good ? EcomsbdColors.goodInk : slMain,
              backgroundColor: const Color(0xFFF1F2F7),
            ),
          ),
        ),
        if (note != null && note!.isNotEmpty) ...<Widget>[
          const SizedBox(height: 3),
          Text(note!, style: slHint),
        ],
      ],
    ),
  );
}

/// From the opened link to the delivered parcel; each bar against the widest.
class _Funnel extends StatelessWidget {
  const _Funnel(this.data);

  final AnalyticsReport data;

  @override
  Widget build(BuildContext context) {
    final f = data.funnel;
    final now = data.current;
    final people = _int(f['people']);
    final orders = _int(f['orders']);
    final delivered = _int(f['delivered']);
    final most = people > orders ? people : orders;
    final left = _int(f['bots']) + _int(f['previews']);
    final of100 = f['orders_of_people_bps'] is num
        ? (_int(f['orders_of_people_bps']) / 100).round()
        : null;
    String n(int value) => context.digits(value);
    final rest = <String>[
      if (now.onWay > 0)
        context.mv('s.an.onWay', <String, Object?>{'n': n(now.onWay)}),
      if (now.returned > 0)
        context.mv('s.an.backN', <String, Object?>{'n': n(now.returned)}),
      if (_int(now.json['cancelled']) > 0)
        context.mv('s.an.cancelled', <String, Object?>{
          'n': n(_int(now.json['cancelled'])),
        }),
    ];
    return SlCard(
      key: const ValueKey<String>('analytics-funnel'),
      title: context.mv('s.an.funnel'),
      children: <Widget>[
        _BarLine(
          name: context.mv('s.an.people'),
          value: n(people),
          share: barShare(people, most),
          note: left > 0
              ? context.mv('s.an.bots', <String, Object?>{'n': n(left)})
              : context.mv('s.an.noBots'),
        ),
        _BarLine(
          name: context.mv('s.an.made'),
          value: n(orders),
          share: barShare(orders, most),
          note: of100 == null || of100 > 100
              ? context.mv('s.an.codes')
              : of100 < 1
              ? context.mv('s.an.under1')
              : context.mv('s.an.of100', <String, Object?>{'n': n(of100)}),
        ),
        _BarLine(
          name: context.mv('s.an.delivered'),
          value: n(delivered),
          share: barShare(delivered, most),
          good: true,
          note: f['delivery_rate_bps'] == null
              ? null
              : context.mv('s.an.ofFinished', <String, Object?>{
                  'pct': context.rate(f['delivery_rate_bps']),
                }),
        ),
        if (rest.isNotEmpty) Text(rest.join(', '), style: slText),
        if (f['clicks_since'] case final String since)
          Text(
            context.mv('s.an.since', <String, Object?>{
              'day': context.dayOf(since),
            }),
            style: slHint,
          ),
      ],
    );
  }
}

class _Split extends StatelessWidget {
  const _Split({
    required this.title,
    required this.rows,
    required this.name,
    this.note,
  });

  final String title;
  final List<Json> rows;
  final String Function(String key) name;
  final String? note;

  @override
  Widget build(BuildContext context) {
    final most = rows.fold(
      0,
      (top, row) => _int(row['orders']) > top ? _int(row['orders']) : top,
    );
    return SlCard(
      title: title,
      children: <Widget>[
        if (rows.isEmpty) Text(context.mv('s.an.noOrders'), style: slHint),
        for (final row in rows)
          _BarLine(
            name: name(row['key'] as String? ?? ''),
            value: context.digits(_int(row['orders'])),
            share: barShare(_int(row['orders']), most),
            note: row['delivery_rate_bps'] == null
                ? null
                : context.mv('s.an.arrive', <String, Object?>{
                    'pct': context.rate(row['delivery_rate_bps']),
                  }),
          ),
        if (note != null) Text(note!, style: slHint),
      ],
    );
  }
}

/// The week by time of day. The colour repeats what the best time says in words.
class _When extends StatelessWidget {
  const _When(this.data);

  final AnalyticsReport data;

  static const List<Color> _heat = <Color>[
    Color(0xFFF1F2F7),
    Color(0xFFFFE3D8),
    Color(0xFFFFC3AC),
    Color(0xFFF79A76),
    Color(0xFFE4683A),
    Color(0xFFCF3800),
  ];

  @override
  Widget build(BuildContext context) {
    final cells = data.heatCells;
    final best = data.heatBest;
    final most = cells
        .expand((row) => row)
        .fold(0, (top, value) => value > top ? value : top);
    final day = _int(best?['weekday']);
    final slot = _int(best?['slot']);
    final known =
        best != null && day < weekdays.length && slot < daySlots.length;
    final hour = known ? slotStart[daySlots[slot]]! % 12 : 0;
    final small = slHint.copyWith(fontSize: 12);
    return SlCard(
      key: const ValueKey<String>('analytics-when'),
      tint: known,
      title: context.mv('s.an.when'),
      children: <Widget>[
        Text(
          known
              ? context.mv('s.an.best', <String, Object?>{
                  'day': context.mv('s.an.on.${weekdays[day]}'),
                  'time': context.mv('s.an.at.${daySlots[slot]}'),
                  'hour': context.digits(hour == 0 ? 12 : hour),
                })
              : context.mv('s.an.bestLater'),
          style: known ? slStrong : slHint,
        ),
        if (most > 0)
          Table(
            defaultVerticalAlignment: TableCellVerticalAlignment.middle,
            columnWidths: const <int, TableColumnWidth>{
              0: IntrinsicColumnWidth(),
            },
            children: <TableRow>[
              for (final (s, name) in daySlots.indexed)
                TableRow(
                  children: <Widget>[
                    Padding(
                      padding: const EdgeInsetsDirectional.only(end: 8),
                      child: Text(context.mv('s.an.slot.$name'), style: small),
                    ),
                    for (final (d, on) in weekdays.indexed)
                      Semantics(
                        label:
                            '${context.mv('s.an.on.$on')}, ${context.mv('s.an.slot.$name')}: ${context.mv('s.an.cell', <String, Object?>{'n': context.digits(_cell(cells, s, d))})}',
                        child: Container(
                          height: 26,
                          margin: const EdgeInsets.all(1),
                          decoration: BoxDecoration(
                            color: _heat[heatOf(_cell(cells, s, d), most)],
                            borderRadius: BorderRadius.circular(4),
                          ),
                        ),
                      ),
                  ],
                ),
              TableRow(
                children: <Widget>[
                  const SizedBox.shrink(),
                  for (final on in weekdays)
                    ExcludeSemantics(
                      child: Text(
                        context.mv('s.an.wd.$on'),
                        textAlign: TextAlign.center,
                        maxLines: 1,
                        overflow: TextOverflow.fade,
                        softWrap: false,
                        style: small,
                      ),
                    ),
                ],
              ),
            ],
          ),
      ],
    );
  }

  int _cell(List<List<int>> cells, int slot, int day) =>
      slot < cells.length && day < cells[slot].length ? cells[slot][day] : 0;
}

/// Under the first look: each product, where orders came from, what creators say.
class _More extends StatefulWidget {
  const _More(this.data);

  final AnalyticsReport data;

  @override
  State<_More> createState() => _MoreState();
}

class _MoreState extends State<_More> {
  bool _open = false;

  @override
  Widget build(BuildContext context) {
    final json = widget.data.json;
    final splits = jsonMap(json['splits']);
    final platform = jsonRows(splits['platform']);
    final method = jsonRows(splits['method']);
    final listings = jsonRows(json['listings']);
    final f = jsonMap(json['feedback']);
    final said = _said(context, f);
    if (listings.isEmpty &&
        platform.isEmpty &&
        method.isEmpty &&
        said.isEmpty) {
      return const SizedBox.shrink();
    }
    return MvColumn(
      gap: slGap,
      children: <Widget>[
        SlCard(
          onTap: () => setState(() => _open = !_open),
          children: <Widget>[
            Semantics(
              expanded: _open,
              child: SlLine(
                key: const ValueKey<String>('analytics-more'),
                title: context.mv('s.an.more'),
                action: Icon(
                  _open ? Icons.expand_less_rounded : Icons.expand_more_rounded,
                  color: slSoft,
                ),
              ),
            ),
          ],
        ),
        if (_open) ...<Widget>[
          if (listings.isNotEmpty)
            SlCard(
              title: context.mv('s.an.products'),
              children: <Widget>[
                SlRows(
                  children: <Widget>[
                    for (final row in listings)
                      SlLine(
                        title:
                            (context.bangla ? row['title_bn'] : null)
                                as String? ??
                            row['title'] as String? ??
                            '',
                        sub: context.mv('s.an.line', <String, Object?>{
                          'count': context.digits(_int(row['delivered'])),
                          'pct': context.rate(row['delivery_rate_bps']),
                        }),
                        sum: context.taka(_int(row['sales_paisa'])),
                        sumSub: context.mv('s.an.lineFee', <String, Object?>{
                          'sum': context.taka(_int(row['commission_paisa'])),
                        }),
                        onTap: () => unawaited(
                          openSeller<void>(
                            context,
                            ListingScreen(listingId: '${row['listing_id']}'),
                          ),
                        ),
                      ),
                  ],
                ),
              ],
            ),
          if (platform.isNotEmpty)
            _Split(
              title: context.mv('s.an.apps'),
              rows: platform,
              name: (key) => context.mv('an.pf.$key'),
            ),
          if (method.isNotEmpty)
            _Split(
              title: context.mv('s.an.how'),
              rows: method,
              name: (key) => context.mv('s.an.m.$key'),
            ),
          if (said.isNotEmpty)
            SlCard(
              title: context.mv('s.an.say'),
              children: <Widget>[
                for (final line in said) Text(line, style: slText),
              ],
            ),
        ],
      ],
    );
  }

  List<String> _said(BuildContext context, Json f) {
    final rating = jsonMap(f['rating']);
    final paid = jsonMap(f['statements']);
    final disputes = jsonMap(f['disputes']);
    final reply = f['reply_median_minutes'];
    final stars = rating['rating_avg'] ?? rating['rating'];
    String n(Object? value) => context.digits(_int(value));
    return <String>[
      if (stars is num)
        context.mv('s.an.rated', <String, Object?>{
          'rating': context.digits(stars.toStringAsFixed(1)),
          'n': n(rating['reviews']),
        }),
      if (paid.isNotEmpty)
        context.mv('s.an.onTime', <String, Object?>{
          'on': n(paid['on_time']),
          'all': n(paid['total']),
        }),
      if (reply is num)
        context.mv('s.an.reply', <String, Object?>{
          'time': reply < 120
              ? context.mv('s.an.minutes', <String, Object?>{
                  'n': context.digits(reply.round()),
                })
              : context.mv('s.an.hours', <String, Object?>{
                  'n': context.digits((reply / 60).round()),
                }),
        }),
      if (disputes.isNotEmpty)
        context.mv('s.an.disputes', <String, Object?>{
          'n': n(disputes['total']),
          'solved': n(disputes['solved']),
        }),
      for (final one in jsonRows(f['recent']))
        '“${one['text'] ?? ''}” ${context.mv('s.an.stars', <String, Object?>{'n': n(one['stars'])})}',
    ];
  }
}

/// One creator: orders per day, their posts, and where to go from here.
class _CreatorSales extends ConsumerWidget {
  const _CreatorSales(this.row, {required this.days});

  final AnalyticsCreator row;
  final int days;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = creatorPanelProvider((row.id, days));
    final answer = ref.watch(provider);
    final data = answer.valueOrNull;
    final handle = row.json['handle'] as String?;
    final posts = <String>[
      for (final day in data?.daily ?? const <Json>[])
        if (day['posted'] == true) day['day'] as String? ?? '',
    ];
    final story = jsonMap(data?.story?['params']);
    final stars = jsonMap(data?.json['your_rating'])['stars'];
    String ways(String key) => context.mv('s.an.m.$key');
    return SellerPage(
      key: const ValueKey<String>('creator-sales'),
      title: row.name,
      foot: handle == null
          ? null
          : Row(
              spacing: 10,
              children: <Widget>[
                Expanded(
                  child: SlButton(
                    context.mv('s.msg.page'),
                    big: true,
                    onPressed: () => openCreator(context, handle),
                  ),
                ),
                Expanded(
                  child: SlButton.main(
                    context.mv('s.an.message', <String, Object?>{
                      'name': _first(row.name),
                    }),
                    big: true,
                    onPressed: () => openChatWith(context, handle),
                  ),
                ),
              ],
            ),
      children: <Widget>[
        SlCard(
          children: <Widget>[
            SlPill(
              context.mv('s.an.q.${row.chip}'),
              tone: _chipTone[row.chip] ?? SlPillTone.plain,
            ),
            SlSum(context.mv('s.an.sales'), context.taka(row.salesPaisa)),
            SlSum(
              context.mv('s.an.orders'),
              context.mv('s.an.line', <String, Object?>{
                'count': context.digits(row.delivered),
                'pct': context.rate(row.rateBps),
              }),
            ),
            SlSum(
              context.mv('s.an.commission'),
              context.taka(row.commissionPaisa),
            ),
            SlSum(context.mv('s.an.per'), context.back(row.backX100)),
          ],
        ),
        if (data == null && answer.hasError)
          MvError(answer.error!, onRetry: () => ref.invalidate(provider))
        else if (data == null)
          const MvWait(height: 300)
        else
          SlCard(
            title: context.mv('s.an.perDay'),
            children: <Widget>[
              SalesChart(
                points: <SalesPoint>[
                  for (final day in data.daily)
                    SalesPoint(
                      day['day'] as String? ?? '',
                      _int(day['orders']),
                    ),
                ],
                bars: true,
                money: false,
                label: context.mv('s.an.perDay'),
                name: (day) => posts.contains(day)
                    ? '${context.dayOf(day)}, ${context.mv('s.an.posted')}'
                    : context.dayOf(day),
                short: context.dayOf,
                say: (value) => context.digits(value),
              ),
              Text(
                posts.isEmpty
                    ? context.mv('s.an.noPosts')
                    : context.mv('s.an.posts', <String, Object?>{
                        'days': posts.map(context.dayOf).join(', '),
                      }),
                style: slHint,
              ),
              if (story.isNotEmpty)
                Text(
                  context.mv('s.an.story', <String, Object?>{
                    'app': context.mv('an.pf.${story['platform']}'),
                    'day': context.dayOf('${story['date']}'),
                    'n': context.digits(_int(story['orders'])),
                    'days': context.digits(_int(story['days'])),
                  }),
                  style: slText,
                ),
              if (data.districts.isNotEmpty)
                Text(
                  context.mv('s.an.theirBuyers', <String, Object?>{
                    'places': data.districts
                        .map((one) => one['key'])
                        .join(', '),
                  }),
                  style: slText,
                ),
              if (data.methods.isNotEmpty)
                Text(
                  context.mv('s.an.theirWay', <String, Object?>{
                    'ways': data.methods
                        .map(
                          (one) =>
                              '${ways('${one['key']}')} ${context.digits(_int(one['orders']))}',
                        )
                        .join(', '),
                  }),
                  style: slText,
                ),
              if (stars is num)
                Text(
                  context.mv('s.an.yourStars', <String, Object?>{
                    'n': context.digits(stars.toInt()),
                  }),
                  style: slText,
                ),
            ],
          ),
      ],
    );
  }
}
