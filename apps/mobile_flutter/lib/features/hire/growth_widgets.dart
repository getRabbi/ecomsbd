import 'dart:async';
import 'dart:ui' as ui;

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/hire/growth.dart';
import '../../data/hire/work.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import 'hire_page.dart';
import 'hire_seen.dart';

/// V6 WP-H4 on the phone: badges, swarm join and slots, Spotlight, niche
/// leaderboards and the result card (spec §5).

class BadgeChips extends StatelessWidget {
  const BadgeChips({required this.codes, super.key});

  final List<String> codes;

  @override
  Widget build(BuildContext context) {
    if (codes.isEmpty) return const SizedBox.shrink();
    return Wrap(
      spacing: EcomsbdSpacing.xs,
      runSpacing: EcomsbdSpacing.xs,
      children: <Widget>[
        for (final code in codes)
          Chip(
            key: ValueKey<String>('badge-$code'),
            label: Text(context.tr('hire.g.badge.$code')),
            visualDensity: VisualDensity.compact,
          ),
      ],
    );
  }
}

/// The creator's side of a swarm brief: slots left and Join (hired, paid at once).
class SwarmJoinCard extends ConsumerStatefulWidget {
  const SwarmJoinCard({
    required this.campaignId,
    required this.opportunity,
    required this.onJoined,
    super.key,
  });

  final String campaignId;
  final Json opportunity;
  final VoidCallback onJoined;

  @override
  ConsumerState<SwarmJoinCard> createState() => _SwarmJoinCardState();
}

class _SwarmJoinCardState extends ConsumerState<SwarmJoinCard> {
  String? _platform;
  Object? _error;
  bool _busy = false;

  List<String> get _platforms {
    final items =
        (widget.opportunity['items'] as List<dynamic>? ?? const <dynamic>[])
            .cast<Json>();
    return (items.firstOrNull?['platforms'] as List<dynamic>? ??
            const <dynamic>[])
        .cast<String>();
  }

  Future<void> _join() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final platforms = _platforms;
      await ref
          .read(hireGrowthRepositoryProvider)
          .join(
            widget.campaignId,
            platforms.isEmpty ? null : (_platform ?? platforms.first),
          );
      widget.onJoined();
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final swarm = widget.opportunity['swarm'] as Json;
    final left = (swarm['slots_left'] as num).toInt();
    final price = taka((swarm['slot_price_paisa'] as num).toInt());
    final platforms = _platforms;
    final joined = widget.opportunity['my_slot'] != null;
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(
            context.tr('hire.w.mode.SWARM'),
            style: Theme.of(context).textTheme.titleMedium,
          ),
          Text(
            context.tr('hire.g.joinHint'),
            style: Theme.of(context).textTheme.bodySmall,
          ),
          HireLine(
            left > 0
                ? context.tr('hire.g.slotsLeft', <String, Object?>{
                    'left': left,
                    'slots': swarm['slots'],
                  })
                : context.tr('hire.g.full'),
            price,
          ),
          if (_error != null) Text(errorText(_error!)),
          if (joined)
            Text(
              context.tr('hire.g.joined'),
              key: const ValueKey<String>('swarm-joined'),
            )
          else if (canJoin(widget.opportunity)) ...<Widget>[
            if (platforms.length > 1)
              DropdownButton<String>(
                key: const ValueKey<String>('swarm-platform'),
                value: _platform ?? platforms.first,
                isExpanded: true,
                items: <DropdownMenuItem<String>>[
                  for (final p in platforms)
                    DropdownMenuItem<String>(value: p, child: Text(p)),
                ],
                onChanged: (value) => setState(() => _platform = value),
              ),
            FilledButton(
              key: const ValueKey<String>('swarm-join'),
              onPressed: _busy ? null : () => unawaited(_join()),
              child: Text(
                context.tr('hire.g.join', <String, Object?>{'price': price}),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

/// The seller's side: where the swarm's money is and who joined.
class SwarmSlotsCard extends ConsumerStatefulWidget {
  const SwarmSlotsCard({
    required this.campaignId,
    required this.swarm,
    super.key,
  });

  final String campaignId;
  final Json swarm;

  @override
  ConsumerState<SwarmSlotsCard> createState() => _SwarmSlotsCardState();
}

class _SwarmSlotsCardState extends ConsumerState<SwarmSlotsCard> {
  List<Json> _slots = const <Json>[];

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    try {
      final page = await ref
          .read(hireGrowthRepositoryProvider)
          .slots(widget.campaignId);
      if (mounted) {
        setState(
          () => _slots = (page['items'] as List<dynamic>? ?? const <dynamic>[])
              .cast<Json>(),
        );
      }
    } on Object catch (_) {
      // The money lines below still show; the list stays empty.
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = widget.swarm;
    int paisa(String key) => (s[key] as num?)?.toInt() ?? 0;
    return GlassCard(
      key: const ValueKey<String>('swarm-slots'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(
            context.tr('hire.g.slotsTitle'),
            style: Theme.of(context).textTheme.titleMedium,
          ),
          HireLine(
            context.tr('hire.g.slotsLeft', <String, Object?>{
              'left': s['slots_left'],
              'slots': s['slots'],
            }),
            taka(paisa('slot_price_paisa')),
          ),
          HireLine(
            context.tr('hire.g.money.funded'),
            taka(paisa('funded_paisa')),
          ),
          HireLine(
            context.tr('hire.g.money.unassigned'),
            taka(paisa('unassigned_paisa')),
          ),
          if (paisa('refunded_paisa') > 0)
            HireLine(
              context.tr('hire.g.money.refunded'),
              taka(paisa('refunded_paisa')),
            ),
          for (final slot in _slots)
            HireLine(
              '#${slot['position']} @${slot['handle'] ?? '—'}',
              context.tr('hire.g.slotState.${slot['state']}'),
            ),
        ],
      ),
    );
  }
}

/// This week's rising creators (Explore): a new order every Dhaka week.
class SpotlightRail extends ConsumerStatefulWidget {
  const SpotlightRail({super.key});

  @override
  ConsumerState<SpotlightRail> createState() => _SpotlightRailState();
}

class _SpotlightRailState extends ConsumerState<SpotlightRail> {
  List<Json> _items = const <Json>[];

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    try {
      final page = await ref.read(hireGrowthRepositoryProvider).spotlight();
      if (mounted) {
        setState(
          () => _items = (page['items'] as List<dynamic>? ?? const <dynamic>[])
              .cast<Json>(),
        );
      }
    } on Object catch (_) {
      // No rail when it cannot load; Explore works without it.
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_items.isEmpty) return const SizedBox.shrink();
    return GlassCard(
      key: const ValueKey<String>('spotlight'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(
            context.tr('hire.g.spotlight'),
            style: Theme.of(context).textTheme.titleMedium,
          ),
          Text(
            context.tr('hire.g.spotlightHint'),
            style: Theme.of(context).textTheme.bodySmall,
          ),
          Wrap(
            spacing: EcomsbdSpacing.xs,
            runSpacing: EcomsbdSpacing.xs,
            children: <Widget>[
              for (final c in _items)
                HireSeen(
                  surface: 'spotlight',
                  id: c['handle'] as String,
                  child: Chip(
                    label: Text('${c['display_name']} @${c['handle']}'),
                  ),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

/// This month's niche boards (opt-in creators only), for both sides.
class LeaderboardScreen extends ConsumerStatefulWidget {
  const LeaderboardScreen({super.key});

  @override
  ConsumerState<LeaderboardScreen> createState() => _LeaderboardScreenState();
}

class _LeaderboardScreenState extends ConsumerState<LeaderboardScreen> {
  String _metric = boardMetrics.first;
  String _niche = boardAll;
  Json? _board;
  Object? _error;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    try {
      final board = await ref
          .read(hireGrowthRepositoryProvider)
          .board(_metric, _niche);
      if (mounted) setState(() => _board = board);
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    }
  }

  void _pick({String? metric, String? niche}) {
    setState(() {
      _metric = metric ?? _metric;
      _niche = niche ?? _niche;
      _board = null;
    });
    unawaited(_load());
  }

  @override
  Widget build(BuildContext context) {
    final board = _board;
    final entries = (board?['entries'] as List<dynamic>? ?? const <dynamic>[])
        .cast<Json>();
    final niches = <String>{
      boardAll,
      ...(board?['niches'] as List<dynamic>? ?? const <dynamic>[])
          .cast<String>(),
    }.toList();
    return HirePage(
      title: context.tr('hire.g.boards'),
      description: context.tr('hire.g.boardsHint'),
      children: <Widget>[
        GlassCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Wrap(
                spacing: EcomsbdSpacing.xs,
                children: <Widget>[
                  for (final m in boardMetrics)
                    ChoiceChip(
                      key: ValueKey<String>('board-$m'),
                      label: Text(context.tr('hire.g.metric.$m')),
                      selected: _metric == m,
                      onSelected: (_) => _pick(metric: m),
                    ),
                ],
              ),
              DropdownButton<String>(
                value: niches.contains(_niche) ? _niche : boardAll,
                isExpanded: true,
                items: <DropdownMenuItem<String>>[
                  for (final n in niches)
                    DropdownMenuItem<String>(
                      value: n,
                      child: Text(
                        n == boardAll ? context.tr('hire.g.nicheAll') : n,
                      ),
                    ),
                ],
                onChanged: (value) => _pick(niche: value),
              ),
              if (_error != null) Text(errorText(_error!)),
              if (board == null && _error == null)
                const Center(child: EcomsLogoLoader(size: 72))
              else if (entries.isEmpty)
                Text(context.tr('hire.g.boardEmpty'))
              else
                for (final e in entries)
                  HireLine(
                    '${e['rank']}. ${e['display_name'] ?? e['handle']}',
                    _metric == 'VIEWS'
                        ? context.tr('hire.g.views', <String, Object?>{
                            'n': e['views'] ?? 0,
                          })
                        : (e['orders_band'] as String? ?? '—'),
                  ),
            ],
          ),
        ),
      ],
    );
  }
}

/// The result card on a hire: the creator asks, the seller agrees, the creator
/// saves the image (drawn on the device, like Overlay Studio's PNGs).
class ResultCardSection extends ConsumerStatefulWidget {
  const ResultCardSection({
    required this.hire,
    required this.onChanged,
    super.key,
  });

  final HireRow hire;
  final VoidCallback onChanged;

  @override
  ConsumerState<ResultCardSection> createState() => _ResultCardSectionState();
}

class _ResultCardSectionState extends ConsumerState<ResultCardSection> {
  final _boundary = GlobalKey();
  Json? _card;
  Object? _error;

  String? get _state => widget.hire.json['result_card'] as String?;

  @override
  void initState() {
    super.initState();
    if (_state != null) unawaited(_load());
  }

  @override
  void didUpdateWidget(ResultCardSection old) {
    super.didUpdateWidget(old);
    if (old.hire.json['result_card'] != _state && _state != null) {
      unawaited(_load());
    }
  }

  Future<void> _load() async {
    try {
      final card = await ref
          .read(hireGrowthRepositoryProvider)
          .card(widget.hire.id);
      if (mounted) setState(() => _card = card);
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    }
  }

  Future<void> _act(String action) async {
    try {
      await ref
          .read(hireGrowthRepositoryProvider)
          .cardStep(widget.hire.id, action);
      widget.onChanged();
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    }
  }

  Future<void> _save() async {
    final boundary =
        _boundary.currentContext?.findRenderObject() as RenderRepaintBoundary?;
    if (boundary == null) return;
    final image = await boundary.toImage(
      pixelRatio: 1080 / boundary.size.width,
    );
    final data = await image.toByteData(format: ui.ImageByteFormat.png);
    if (data == null) return;
    await FilePicker.saveFile(
      fileName: 'ecomsbd-result-${widget.hire.id.substring(0, 8)}.png',
      bytes: data.buffer.asUint8List(),
    );
  }

  @override
  Widget build(BuildContext context) {
    final hire = widget.hire;
    final actions = cardActions(
      seller: hire.seller,
      state: hire.state,
      card: _state,
    );
    if (actions.isEmpty && _state == null) return const SizedBox.shrink();
    final card = _card;
    final headline = card == null ? null : cardHeadline(card);
    return GlassCard(
      key: const ValueKey<String>('result-card'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Text(
            context.tr('hire.g.card'),
            style: Theme.of(context).textTheme.titleMedium,
          ),
          Text(
            context.tr('hire.g.cardHint'),
            style: Theme.of(context).textTheme.bodySmall,
          ),
          if (_state != null) Text(context.tr('hire.g.cardState.$_state')),
          if (_error != null) Text(errorText(_error!)),
          for (final a in actions)
            FilledButton(
              key: ValueKey<String>('card-$a'),
              onPressed: () => unawaited(_act(a)),
              child: Text(
                context.tr(switch (a) {
                  'ask' => 'hire.g.cardAsk',
                  'allow' => 'hire.g.cardAllow',
                  _ => 'hire.g.cardRefuse',
                }),
              ),
            ),
          if (card?['state'] == 'ALLOWED' && headline == null)
            Text(context.tr('hire.g.cardNothing')),
          if (headline != null && !hire.seller) ...<Widget>[
            RepaintBoundary(
              key: _boundary,
              child: AspectRatio(
                aspectRatio: 4 / 5,
                child: _CardImage(
                  headline: context.tr(headline.key, <String, Object?>{
                    'n': headline.n,
                    'format': hire.json['title'] ?? '',
                  }),
                  sub: context.tr('hire.g.cardSub', <String, Object?>{
                    'shop': card?['shop'] ?? '',
                  }),
                  who: card?['creator'] as String? ?? '',
                ),
              ),
            ),
            OutlinedButton(
              key: const ValueKey<String>('card-save'),
              onPressed: () => unawaited(_save()),
              child: Text(context.tr('hire.g.cardDownload')),
            ),
          ],
        ],
      ),
    );
  }
}

class _CardImage extends StatelessWidget {
  const _CardImage({
    required this.headline,
    required this.sub,
    required this.who,
  });

  final String headline;
  final String sub;
  final String who;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: const BoxDecoration(
      gradient: LinearGradient(
        begin: Alignment.topLeft,
        end: Alignment.bottomRight,
        colors: <Color>[Color(0xFF0F766E), Color(0xFF134E4A)],
      ),
    ),
    child: Padding(
      padding: const EdgeInsets.all(EcomsbdSpacing.lg),
      child: DefaultTextStyle(
        style: const TextStyle(color: Colors.white),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            const Text(
              'ecomsbd',
              style: TextStyle(fontWeight: FontWeight.w600),
            ),
            const Spacer(),
            Text(
              headline,
              style: const TextStyle(fontSize: 26, fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: EcomsbdSpacing.sm),
            Text(sub),
            const Spacer(),
            Text(who, style: const TextStyle(fontWeight: FontWeight.w600)),
          ],
        ),
      ),
    ),
  );
}
