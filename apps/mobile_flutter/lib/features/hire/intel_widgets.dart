import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/money.dart';
import '../../data/hire/intel.dart';
import '../../data/hire/work.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import 'hire_page.dart';
import 'hire_seen.dart';

/// V6 Phase H5 on the phone: predictions, advice, Value Score, team and
/// recommendations.

/// Predicted views of a bid: the median, P10–P90 and a bar (H5.1).
class PredictionLine extends StatelessWidget {
  const PredictionLine({required this.prediction, super.key});

  final Json prediction;

  @override
  Widget build(BuildContext context) {
    final bar = predictionBar(prediction);
    final share = exposurePercent(prediction);
    final scheme = Theme.of(context).colorScheme;
    final range = context.tr('hire.i.range', <String, Object?>{
      'low': prediction['p10'],
      'high': prediction['p90'],
    });
    final notes = <String>[
      context.tr('hire.i.basis', <String, Object?>{'n': prediction['videos']}),
      if (share != null)
        context.tr('hire.i.exposure', <String, Object?>{'pct': share}),
      if (prediction['learned'] == true) context.tr('hire.i.learned'),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        HireLine(
          context.tr('hire.i.views'),
          '${prediction['median']} · $range',
        ),
        Semantics(
          label: range,
          child: SizedBox(
            height: 14,
            child: LayoutBuilder(
              builder: (context, box) {
                final w = box.maxWidth;
                return Stack(
                  children: <Widget>[
                    Positioned(
                      left: 0,
                      right: 0,
                      top: 3,
                      height: 8,
                      child: DecoratedBox(
                        decoration: BoxDecoration(
                          color: scheme.primary.withValues(alpha: 0.12),
                          borderRadius: BorderRadius.circular(8),
                        ),
                      ),
                    ),
                    Positioned(
                      left: w * bar.p25 / 100,
                      width: w * ((bar.median - bar.p25).clamp(1, 100)) / 100,
                      top: 3,
                      height: 8,
                      child: DecoratedBox(
                        decoration: BoxDecoration(
                          color: scheme.primary.withValues(alpha: 0.45),
                          borderRadius: BorderRadius.circular(8),
                        ),
                      ),
                    ),
                    Positioned(
                      left: (w * bar.median / 100 - 1).clamp(0, w - 3),
                      width: 3,
                      top: 0,
                      height: 14,
                      child: ColoredBox(color: scheme.primary),
                    ),
                  ],
                );
              },
            ),
          ),
        ),
        const SizedBox(height: EcomsbdSpacing.xs),
        Text(notes.join(' · '), style: Theme.of(context).textTheme.bodySmall),
      ],
    );
  }
}

String _cpmLine(BuildContext context, Json cpm) =>
    '${context.tr('hire.i.cpm', <String, Object?>{'mid': taka((cpm['median_paisa'] as num).toInt()), 'low': taka((cpm['p25_paisa'] as num).toInt()), 'high': taka((cpm['p75_paisa'] as num).toInt())})}'
    ' · ${context.tr('hire.i.dataPoints', <String, Object?>{'n': cpm['data_points']})}';

/// Both advisors answer this below 30 market prices: "not enough data yet".
const String notEnoughData = 'NOT_ENOUGH_DATA';

/// H5.2: "Fair range for you" on the creator's bid sheet (advice only).
class FairRangeCard extends ConsumerStatefulWidget {
  const FairRangeCard({
    required this.campaignId,
    required this.platform,
    this.itemId,
    super.key,
  });

  final String campaignId;
  final String platform;
  final String? itemId;

  @override
  ConsumerState<FairRangeCard> createState() => _FairRangeCardState();
}

class _FairRangeCardState extends ConsumerState<FairRangeCard> {
  Json? _advice;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void didUpdateWidget(FairRangeCard old) {
    super.didUpdateWidget(old);
    if (old.platform != widget.platform || old.itemId != widget.itemId) {
      unawaited(_load());
    }
  }

  Future<void> _load() async {
    try {
      final got = await ref
          .read(hireIntelRepositoryProvider)
          .bidAdvice(widget.campaignId, widget.platform, itemId: widget.itemId);
      if (mounted) setState(() => _advice = got);
    } on Object {
      if (mounted) setState(() => _advice = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    final a = _advice;
    if (a == null) return const SizedBox.shrink();
    final fair = a['fair'] as Json?;
    final cpm = a['cpm'] as Json?;
    final inside = (a['acceptance'] as Json?)?['inside'] as Json?;
    final above = (a['acceptance'] as Json?)?['above'] as Json?;
    final small = Theme.of(context).textTheme.bodySmall;
    return Column(
      key: const ValueKey<String>('fair-range'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Text(
          fair == null
              ? context.tr(
                  a['status'] == notEnoughData
                      ? 'hire.i.notEnoughData'
                      : 'hire.i.fairNone',
                )
              : context.tr('hire.i.fair', <String, Object?>{
                  'low': taka((fair['low_paisa'] as num).toInt()),
                  'high': taka((fair['high_paisa'] as num).toInt()),
                }),
          style: Theme.of(context).textTheme.titleSmall,
        ),
        if (a['prediction'] is Json)
          PredictionLine(prediction: a['prediction'] as Json),
        if (cpm != null) Text(_cpmLine(context, cpm), style: small),
        if (inside != null)
          Text(
            context.tr('hire.i.acceptInside', <String, Object?>{
                  'pct': percentOf(inside['rate_bps'] as num),
                  'n': inside['decided'],
                }) +
                (above == null
                    ? ''
                    : ' ${context.tr('hire.i.acceptAbove', <String, Object?>{'pct': percentOf(above['rate_bps'] as num), 'n': above['decided']})}'),
            style: small,
          ),
        Text(context.tr('hire.i.adviceOnly'), style: small),
      ],
    );
  }
}

/// H5.2: the seller's budget advisor on the wizard's budget step.
class BudgetAdviceCard extends ConsumerStatefulWidget {
  const BudgetAdviceCard({required this.body, this.onAdvice, super.key});

  /// `null` until the budget, format and platforms are set.
  final Json? body;

  /// The answer, for the wizard's format step (fees P1).
  final ValueChanged<Json>? onAdvice;

  @override
  ConsumerState<BudgetAdviceCard> createState() => _BudgetAdviceCardState();
}

class _BudgetAdviceCardState extends ConsumerState<BudgetAdviceCard> {
  Json? _advice;
  Object? _error;
  bool _busy = false;

  Future<void> _ask() async {
    final body = widget.body;
    if (body == null) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final got = await ref
          .read(hireIntelRepositoryProvider)
          .budgetAdvice(body);
      if (mounted) {
        setState(() => _advice = got);
        widget.onAdvice?.call(got);
      }
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _span(BuildContext context, String label, Json? span) {
    if (span == null) {
      return HireLine(context.tr(label), context.tr('hire.i.notEnoughData'));
    }
    return HireLine(
      context.tr(label),
      context.tr('hire.i.span', <String, Object?>{
        'low': span['p10'],
        'high': span['p90'],
        'mid': span['median'],
      }),
    );
  }

  @override
  Widget build(BuildContext context) {
    final a = _advice;
    final small = Theme.of(context).textTheme.bodySmall;
    final views = a?['views'] as Json?;
    final creators = a?['creators'] as num?;
    final price = a?['typical_price_paisa'] as num?;
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(
            context.tr('hire.i.budgetTitle'),
            style: Theme.of(context).textTheme.titleMedium,
          ),
          OutlinedButton(
            key: const ValueKey<String>('budget-advice'),
            onPressed: widget.body == null || _busy
                ? null
                : () => unawaited(_ask()),
            child: Text(context.tr('hire.i.advise')),
          ),
          if (_error != null) Text(errorText(_error!), style: small),
          if (a?['status'] == notEnoughData)
            Text(
              context.tr('hire.i.notEnoughData'),
              key: const ValueKey<String>('budget-not-enough-data'),
              style: Theme.of(context).textTheme.titleSmall,
            )
          else if (a != null && views == null)
            Text(context.tr('hire.i.noViews'), style: small),
          if (views != null) ...<Widget>[
            if (creators != null && price != null)
              Text(
                creators > 0
                    ? context.tr('hire.i.creators', <String, Object?>{
                        'n': creators,
                        'price': taka(price.toInt()),
                      })
                    : context.tr('hire.i.noCreator', <String, Object?>{
                        'price': taka(price.toInt()),
                      }),
                style: Theme.of(context).textTheme.titleSmall,
              ),
            _span(context, 'hire.i.budgetViews', views),
            _span(context, 'hire.i.budgetClicks', a!['clicks'] as Json?),
            _span(context, 'hire.i.budgetOrders', a['orders'] as Json?),
            _span(
              context,
              'hire.i.budgetDelivered',
              a['delivered_orders'] as Json?,
            ),
            if (a['basis'] != null)
              Text(context.tr('hire.i.basis.${a['basis']}'), style: small),
            if (a['cpm'] is Json)
              Text(_cpmLine(context, a['cpm'] as Json), style: small),
            Text(context.tr('hire.i.adviceOnly'), style: small),
          ],
        ],
      ),
    );
  }
}

/// H5.3: a bid's Value Score, its badges and the creator's record.
class ValueLine extends StatelessWidget {
  const ValueLine({required this.value, super.key});

  final Json? value;

  @override
  Widget build(BuildContext context) {
    final v = value;
    if (v == null) {
      return HireLine(context.tr('hire.i.value'), context.tr('hire.i.noScore'));
    }
    final onTime = v['on_time'] as Json;
    final badges = (v['badges'] as List<dynamic>).cast<String>();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        HireLine(
          context.tr('hire.i.value'),
          context.tr('hire.i.valueLine', <String, Object?>{
            'rank': v['rank'],
            'views': v['views_per_taka'],
          }),
        ),
        Text(
          v['new'] == true
              ? context.tr('hire.i.newCreator')
              : context.tr('hire.i.onTime', <String, Object?>{
                  'done': onTime['done'],
                  'of': onTime['of'],
                }),
          style: Theme.of(context).textTheme.bodySmall,
        ),
        if (badges.isNotEmpty)
          Wrap(
            spacing: EcomsbdSpacing.sm,
            children: <Widget>[
              for (final badge in badges)
                Chip(label: Text(context.tr('hire.i.badge.$badge'))),
            ],
          ),
      ],
    );
  }
}

/// H5.3: the suggested team (§4.5). The seller edits it; nothing is hired here.
class TeamSuggestionCard extends ConsumerStatefulWidget {
  const TeamSuggestionCard({
    required this.campaignId,
    this.canInvite = false,
    super.key,
  });

  final String campaignId;

  /// A swarm that takes creators: its team is who to invite.
  final bool canInvite;

  @override
  ConsumerState<TeamSuggestionCard> createState() => _TeamSuggestionCardState();
}

class _TeamSuggestionCardState extends ConsumerState<TeamSuggestionCard> {
  final _budget = TextEditingController();
  final Set<String> _dropped = <String>{};
  Json? _team;
  Json? _invited;
  Object? _error;
  bool _busy = false;

  @override
  void dispose() {
    _budget.dispose();
    super.dispose();
  }

  /// `null`: not an amount. An empty field asks for what the brief has left.
  int? get _typed {
    final digits = normalizeDigits(_budget.text.replaceAll(',', '').trim());
    return RegExp(r'^[1-9]\d{0,8}$').hasMatch(digits)
        ? int.parse(digits) * 100
        : null;
  }

  Future<void> _ask() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final got = await ref
          .read(hireIntelRepositoryProvider)
          .team(widget.campaignId, budgetPaisa: _typed);
      if (mounted) {
        setState(() {
          _team = got;
          _invited = null;
          _dropped.clear();
        });
      }
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _inviteTeam(List<Json> members) async {
    final handles = <String>[
      for (final m in members)
        if (!_dropped.contains(memberKey(m))) m['handle'] as String,
    ];
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final sent = <dynamic>[];
      final skipped = <dynamic>[];
      // The invite route takes 20 handles at a time.
      for (var i = 0; i < handles.length; i += 20) {
        final end = i + 20 < handles.length ? i + 20 : handles.length;
        final got = await ref
            .read(hireIntelRepositoryProvider)
            .invite(widget.campaignId, handles.sublist(i, end));
        sent.addAll(got['sent'] as List<dynamic>);
        skipped.addAll(got['skipped'] as List<dynamic>);
      }
      if (mounted) {
        setState(
          () => _invited = <String, dynamic>{'sent': sent, 'skipped': skipped},
        );
      }
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final team = _team;
    final members = (team?['members'] as List<dynamic>? ?? const <dynamic>[])
        .cast<Json>();
    final totals = team == null ? null : teamTotals(team, _dropped);
    final swarm = team?['source'] == 'CREATORS';
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(context.tr('hire.i.team'), style: text.titleMedium),
          Text(context.tr('hire.i.teamHint'), style: text.bodySmall),
          TextField(
            key: const ValueKey<String>('team-budget'),
            controller: _budget,
            keyboardType: TextInputType.number,
            decoration: InputDecoration(
              labelText: context.tr('hire.i.teamBudget'),
            ),
            onChanged: (_) => setState(() {}),
          ),
          OutlinedButton(
            key: const ValueKey<String>('team-ask'),
            onPressed:
                _busy || (_budget.text.trim().isNotEmpty && _typed == null)
                ? null
                : () => unawaited(_ask()),
            child: Text(context.tr('hire.i.teamAsk')),
          ),
          if (_error != null) Text(errorText(_error!), style: text.bodySmall),
          if (team != null && members.isEmpty)
            Text(context.tr('hire.i.teamNone'), style: text.bodySmall),
          for (final m in members)
            Row(
              children: <Widget>[
                Checkbox(
                  key: ValueKey<String>('team-${memberKey(m)}'),
                  value: !_dropped.contains(memberKey(m)),
                  onChanged: (on) => setState(
                    () => on ?? false
                        ? _dropped.remove(memberKey(m))
                        : _dropped.add(memberKey(m)),
                  ),
                ),
                Expanded(
                  child: Text(
                    '${m['display_name'] ?? '@${m['handle']}'}'
                    ' · ${taka((m['funding_paisa'] as num).toInt())}',
                  ),
                ),
              ],
            ),
          if (totals != null && members.isNotEmpty) ...<Widget>[
            Text(
              context.tr(
                totals.leftPaisa < 0 ? 'hire.i.teamOver' : 'hire.i.teamTotal',
                <String, Object?>{
                  'n': totals.count,
                  'total': taka(totals.totalPaisa),
                  'left': taka(totals.leftPaisa < 0 ? 0 : totals.leftPaisa),
                },
              ),
              style: text.titleSmall,
            ),
            if (_dropped.isEmpty && (team!['overlap_bps'] as num) >= 100)
              Text(
                context.tr('hire.i.teamOverlap', <String, Object?>{
                  'pct': percentOf(team['overlap_bps'] as num),
                }),
                style: text.bodySmall,
              ),
            Text(
              context.tr(swarm ? 'hire.i.teamSwarm' : 'hire.i.teamEdit'),
              style: text.bodySmall,
            ),
            if (swarm && widget.canInvite)
              FilledButton(
                key: const ValueKey<String>('team-invite'),
                onPressed: _busy || totals.count == 0 || _invited != null
                    ? null
                    : () => unawaited(_inviteTeam(members)),
                child: Text(context.tr('hire.i.teamInvite')),
              ),
            if (_invited != null) InvitedLine(result: _invited!),
          ],
        ],
      ),
    );
  }
}

/// How many invites went out, and who was left out.
class InvitedLine extends StatelessWidget {
  const InvitedLine({required this.result, super.key});

  final Json result;

  @override
  Widget build(BuildContext context) {
    final sent = (result['sent'] as List<dynamic>).length;
    final skipped = (result['skipped'] as List<dynamic>).cast<Json>();
    final names = skipped.map((s) => '@${s['handle']}').join(', ');
    return Text(
      context.tr('hire.w.invited', <String, Object?>{'n': sent}) +
          (skipped.isEmpty
              ? ''
              : ' · ${context.tr('hire.w.skipped', <String, Object?>{'list': names})}'),
      key: const ValueKey<String>('invited'),
      style: Theme.of(context).textTheme.bodySmall,
    );
  }
}

/// H5.4: who suits this brief (§4.4), to invite one by one or the best ten.
class RecommendedCreatorsCard extends ConsumerStatefulWidget {
  const RecommendedCreatorsCard({required this.campaignId, super.key});

  final String campaignId;

  @override
  ConsumerState<RecommendedCreatorsCard> createState() =>
      _RecommendedCreatorsCardState();
}

class _RecommendedCreatorsCardState
    extends ConsumerState<RecommendedCreatorsCard> {
  Json? _page;
  Json? _result;
  Object? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    try {
      final got = await ref
          .read(hireIntelRepositoryProvider)
          .recommended(widget.campaignId);
      if (mounted) setState(() => _page = got);
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    }
  }

  Future<void> _send(Future<Json> Function(HireIntelRepository) work) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final got = await work(ref.read(hireIntelRepositoryProvider));
      if (mounted) setState(() => _result = got);
      await _load();
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final page = _page;
    final people = (page?['items'] as List<dynamic>? ?? const <dynamic>[])
        .cast<Json>();
    final open = page?['can_invite'] == true;
    final free = people.where((p) => p['invite_capped'] != true).length;
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(context.tr('hire.i.rec'), style: text.titleMedium),
          Text(context.tr('hire.i.recHint'), style: text.bodySmall),
          if (_error != null) Text(errorText(_error!), style: text.bodySmall),
          if (_result != null) InvitedLine(result: _result!),
          if (page != null && people.isEmpty)
            Text(context.tr('hire.i.recNone'), style: text.bodySmall),
          if (open && free > 1)
            FilledButton(
              key: const ValueKey<String>('invite-top'),
              onPressed: _busy
                  ? null
                  : () => unawaited(
                      _send((repo) => repo.inviteTop(widget.campaignId)),
                    ),
              child: Text(
                context.tr('hire.i.recInviteTop', <String, Object?>{
                  'n': free < inviteTopMax ? free : inviteTopMax,
                }),
              ),
            ),
          for (final p in people) ...<Widget>[
            const Divider(),
            HireSeen(
              key: ValueKey<String>('seen-${p['handle']}'),
              surface: 'brief_creators',
              id: p['handle'] as String,
              child: Text(
                '${p['display_name']} · @${p['handle']}',
                style: text.titleSmall,
              ),
            ),
            if (p['price_paisa'] != null && p['price_source'] != null)
              Text(
                context.tr(
                  'hire.i.price.${p['price_source']}',
                  <String, Object?>{
                    'price': taka((p['price_paisa'] as num).toInt()),
                  },
                ),
              ),
            if (p['prediction'] is Json)
              PredictionLine(prediction: p['prediction'] as Json),
            Wrap(
              spacing: EcomsbdSpacing.sm,
              children: <Widget>[
                for (final why in (p['why'] as List<dynamic>).cast<String>())
                  Chip(label: Text(context.tr('hire.i.why.$why'))),
              ],
            ),
            if (open)
              OutlinedButton(
                key: ValueKey<String>('invite-${p['handle']}'),
                onPressed: _busy || p['invite_capped'] == true
                    ? null
                    : () => unawaited(
                        _send(
                          (repo) => repo.invite(widget.campaignId, <String>[
                            p['handle'] as String,
                          ]),
                        ),
                      ),
                child: Text(
                  context.tr(
                    p['invite_capped'] == true
                        ? 'hire.i.recCapped'
                        : 'hire.i.recInvite',
                  ),
                ),
              ),
          ],
        ],
      ),
    );
  }
}
