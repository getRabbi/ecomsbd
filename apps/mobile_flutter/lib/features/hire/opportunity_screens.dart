import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/money.dart';
import '../../data/hire/work.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../market_trust/trust_views.dart';
import 'brief_lines.dart';
import 'growth_widgets.dart';
import 'hire_page.dart';
import 'hire_seen.dart';
import 'intel_widgets.dart';

/// V6 WP-H2.5: open briefs for this creator, newest first with eligibility reasons.
class OpportunitiesScreen extends ConsumerWidget {
  const OpportunitiesScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return HirePage(
      title: context.tr('hire.w.opportunities'),
      description: context.tr('hire.w.opportunitiesHint'),
      children: <Widget>[
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: TextButton.icon(
            key: const ValueKey<String>('opportunities-boards'),
            icon: const Icon(Icons.leaderboard_outlined),
            label: Text(context.tr('hire.g.boards')),
            onPressed: () => unawaited(
              Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => const LeaderboardScreen(),
                ),
              ),
            ),
          ),
        ),
        ...opportunityFeed(context, ref),
      ],
    );
  }
}

/// The ranked briefs as list rows; the Opportunities screen and the Creator
/// Studio's Opportunities tab (WP "Two personas") show the same list.
List<Widget> opportunityFeed(BuildContext context, WidgetRef ref) {
  final feed = ref.watch(opportunitiesProvider);
  return feed.when(
    data: (rows) => rows.isEmpty
        ? <Widget>[
            GlassCard(
              child: EmptyState(
                icon: Icons.campaign_outlined,
                title: context.tr('hire.w.noOpportunities'),
                message: '',
              ),
            ),
          ]
        : <Widget>[
            for (final o in rows)
              HireSeen(
                key: ValueKey<String>('seen-${o['id']}'),
                surface: 'opportunities',
                id: o['id'] as String,
                child: GlassCard(
                  child: InkWell(
                    key: ValueKey<String>('opportunity-${o['id']}'),
                    onTap: () => unawaited(
                      Navigator.of(context).push(
                        MaterialPageRoute<void>(
                          builder: (_) =>
                              OpportunityScreen(campaignId: o['id'] as String),
                        ),
                      ),
                    ),
                    child: _OpportunityCard(opportunity: o),
                  ),
                ),
              ),
          ],
    loading: () => const <Widget>[Center(child: EcomsLogoLoader(size: 72))],
    error: (error, _) => <Widget>[GlassCard(child: Text(errorText(error)))],
  );
}

class _OpportunityCard extends StatelessWidget {
  const _OpportunityCard({required this.opportunity});

  final Json opportunity;

  @override
  Widget build(BuildContext context) {
    final brief = opportunity['brief'] as Json? ?? const <String, dynamic>{};
    final max = brief['per_creator_max_paisa'] as num?;
    final until = (brief['timeline'] as Json?)?['apply_until'] as String?;
    final reasons =
        (opportunity['reasons'] as List<dynamic>? ?? const <dynamic>[])
            .cast<String>();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Text(
          brief['title'] as String? ?? '',
          style: Theme.of(context).textTheme.titleMedium,
        ),
        if (max != null)
          HireLine(
            context.tr('hire.w.perCreatorMax', <String, Object?>{
              'amount': taka(max.toInt()),
            }),
            context.tr('hire.w.bidsBand', <String, Object?>{
              'band': opportunity['bids'],
            }),
          ),
        if (until != null)
          HireLine(context.tr('hire.w.applyUntil'), dhakaDay(until)),
        if (opportunity['invited'] == true)
          Text(context.tr('hire.w.invitedChip')),
        if (opportunity['answered'] == true)
          Text(context.tr('hire.i.answered')),
        if (reasons.isEmpty)
          Wrap(
            spacing: EcomsbdSpacing.sm,
            children: <Widget>[
              for (final fit
                  in (opportunity['fit'] as List<dynamic>? ?? const <dynamic>[])
                      .cast<String>())
                Chip(label: Text(context.tr('hire.i.fit.$fit'))),
            ],
          ),
        Wrap(
          spacing: EcomsbdSpacing.sm,
          children: <Widget>[
            for (final r in reasons)
              Text(
                context.tr('hire.w.reason.$r'),
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
          ],
        ),
      ],
    );
  }
}

/// A brief, the bid sheet (or the application) and my bids on it.
class OpportunityScreen extends ConsumerStatefulWidget {
  const OpportunityScreen({required this.campaignId, super.key});

  final String campaignId;

  @override
  ConsumerState<OpportunityScreen> createState() => _OpportunityScreenState();
}

class _OpportunityScreenState extends ConsumerState<OpportunityScreen> {
  Json? _page;
  Object? _error;
  bool _busy = false;
  String? _platform;
  final _price = TextEditingController();
  final _pitch = TextEditingController();

  @override
  void initState() {
    super.initState();
    unawaited(_load());
    unawaited(_opened());
  }

  /// Once per visit, whatever led here (the feed, a notice, the digest).
  Future<void> _opened() async {
    await Future<void>.value();
    if (!mounted) return;
    ref.read(hireEventsProvider).hireOpened('opportunities', widget.campaignId);
  }

  @override
  void dispose() {
    _price.dispose();
    _pitch.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final page = await ref
          .read(hireWorkRepositoryProvider)
          .opportunity(widget.campaignId);
      if (mounted) setState(() => _page = page);
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    }
  }

  Future<void> _run(Future<void> Function() work) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await work();
      ref.invalidate(opportunitiesProvider);
      await _load();
    } on Object catch (error) {
      if (mounted) showNotDone(context, error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Json? get _item => (_page?['items'] as List<dynamic>? ?? const <dynamic>[])
      .cast<Json>()
      .firstOrNull;

  bool get _fixed => (_page?['brief'] as Json?)?['pricing_mode'] == 'FIXED';

  int? get _pricePaisa {
    final digits = normalizeDigits(_price.text.replaceAll(',', '').trim());
    return RegExp(r'^\d{1,9}$').hasMatch(digits)
        ? int.parse(digits) * 100
        : null;
  }

  Future<void> _aiPitch() async {
    try {
      final answer = await ref
          .read(hireWorkRepositoryProvider)
          .aiPitch(widget.campaignId, _item?['id'] as String?);
      final draft = answer['draft'] as Json?;
      if (answer['available'] == true && draft != null && mounted) {
        setState(() => _pitch.text = draft['pitch'] as String);
      } else if (mounted) {
        showNotDone(context, context.tr('hire.w.aiOff'));
      }
    } on Object catch (error) {
      if (mounted) showNotDone(context, error);
    }
  }

  Future<void> _submit() => _run(() async {
    await ref.read(hireWorkRepositoryProvider).submitBid(
      widget.campaignId,
      <String, dynamic>{
        'item_id': _item?['id'],
        'platform': _platform,
        if (!_fixed)
          'terms': <String, dynamic>{
            'model': 'FLAT',
            'price_paisa': _pricePaisa,
          },
        'pitch': _pitch.text.trim(),
      },
    );
    _pitch.clear();
    _price.clear();
  });

  Future<void> _myAction(Json bid, String action) {
    final repo = ref.read(hireWorkRepositoryProvider);
    final id = bid['id'] as String;
    if (action == 'withdraw') return _run(() => repo.myBidStep(id, 'withdraw'));
    return _run(
      () => repo.myBidStep(id, 'counter', <String, dynamic>{
        'accept': action == 'acceptCounter',
      }),
    );
  }

  @override
  Widget build(BuildContext context) {
    final page = _page;
    final text = Theme.of(context).textTheme;
    if (page == null) {
      return HirePage(
        title: context.tr('hire.w.opportunities'),
        children: <Widget>[
          if (_error != null)
            GlassCard(child: Text(errorText(_error!)))
          else
            const Center(child: EcomsLogoLoader(size: 72)),
        ],
      );
    }
    final brief = page['brief'] as Json? ?? const <String, dynamic>{};
    final asked = briefText(brief);
    final draftDue = (brief['timeline'] as Json?)?['draft_due'] as String?;
    final reasons = (page['reasons'] as List<dynamic>? ?? const <dynamic>[])
        .cast<String>();
    final mine = (page['my_bids'] as List<dynamic>? ?? const <dynamic>[])
        .cast<Json>();
    final platforms =
        (_item?['platforms'] as List<dynamic>? ?? const <dynamic>[])
            .cast<String>();
    final canBid =
        page['swarm'] == null &&
        page['accepting'] == true &&
        reasons.isEmpty &&
        mine.isEmpty;
    final ready =
        _pitch.text.trim().length >= 10 &&
        (_fixed || _pricePaisa != null) &&
        (platforms.isEmpty || _platform != null);
    return HirePage(
      title: brief['title'] as String? ?? '',
      description: context.tr('hire.w.opportunitiesHint'),
      children: <Widget>[
        if (_error != null) GlassCard(child: Text(errorText(_error!))),
        GlassCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              if (asked != null) ...<Widget>[
                BriefLines(brief: asked),
                const SizedBox(height: EcomsbdSpacing.sm),
              ],
              if (_fixed && brief['fixed_terms'] is Json)
                Text(
                  context.tr('hire.w.fixedAt', <String, Object?>{
                    'terms': termsLine(brief['fixed_terms'] as Json, taka),
                  }),
                ),
              if (draftDue != null)
                HireLine(context.tr('hire.w.draftDue'), dhakaDay(draftDue)),
              Text(context.tr('hire.w.disclosure'), style: text.bodySmall),
              for (final r in reasons)
                Text(
                  context.tr('hire.w.reason.$r'),
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
              if (reasons.contains('PROTECTED_ONLY') &&
                  mine.isEmpty) ...<Widget>[
                const SizedBox(height: EcomsbdSpacing.sm),
                Text(context.tr('hire.w.protectedOnly')),
                Align(
                  alignment: AlignmentDirectional.centerStart,
                  child: TextButton(
                    key: const ValueKey<String>('see-level'),
                    onPressed: () => unawaited(
                      Navigator.of(context).push(
                        MaterialPageRoute<void>(
                          builder: (context) => HirePage(
                            title: context.tr('mkt.tab.profile'),
                            children: const <Widget>[CreatorTrustView()],
                          ),
                        ),
                      ),
                    ),
                    child: Text(context.tr('hire.w.seeLevel')),
                  ),
                ),
              ],
            ],
          ),
        ),
        if (page['swarm'] is Json)
          SwarmJoinCard(
            campaignId: widget.campaignId,
            opportunity: page,
            onJoined: () {
              ref.invalidate(opportunitiesProvider);
              unawaited(_load());
            },
          ),
        if (mine.isNotEmpty)
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                Text(context.tr('hire.w.myBids'), style: text.titleMedium),
                for (final bid in mine) ...<Widget>[
                  HireLine(
                    context.tr('hire.w.bidState.${bid['state']}'),
                    termsLine(bid['terms'] as Json, taka),
                  ),
                  if (bid['counter'] is Json)
                    Text(
                      context.tr('hire.w.counterFrom', <String, Object?>{
                        'terms': termsLine(
                          (bid['counter'] as Json)['terms'] as Json,
                          taka,
                        ),
                      }),
                    ),
                  Wrap(
                    spacing: EcomsbdSpacing.sm,
                    runSpacing: EcomsbdSpacing.sm,
                    children: <Widget>[
                      for (final action in myBidActions(bid))
                        OutlinedButton(
                          key: ValueKey<String>('mybid-$action'),
                          onPressed: _busy
                              ? null
                              : () => unawaited(_myAction(bid, action)),
                          child: Text(context.tr('hire.w.action.$action')),
                        ),
                    ],
                  ),
                ],
              ],
            ),
          ),
        if (canBid)
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                Text(
                  context.tr(_fixed ? 'hire.w.applySheet' : 'hire.w.bidSheet'),
                  style: text.titleMedium,
                ),
                if (platforms.isNotEmpty)
                  DropdownButton<String>(
                    key: const ValueKey<String>('bid-platform'),
                    isExpanded: true,
                    value: _platform,
                    hint: Text(context.tr('hire.w.platforms')),
                    items: <DropdownMenuItem<String>>[
                      for (final p in platforms)
                        DropdownMenuItem<String>(value: p, child: Text(p)),
                    ],
                    onChanged: (v) => setState(() => _platform = v),
                  ),
                if (!_fixed && _platform != null)
                  FairRangeCard(
                    campaignId: widget.campaignId,
                    platform: _platform!,
                    itemId: _item?['id'] as String?,
                  ),
                if (!_fixed)
                  TextField(
                    key: const ValueKey<String>('bid-price'),
                    controller: _price,
                    keyboardType: TextInputType.number,
                    decoration: InputDecoration(
                      labelText: context.tr('hire.w.counterPrice'),
                    ),
                    onChanged: (_) => setState(() {}),
                  ),
                TextField(
                  key: const ValueKey<String>('bid-pitch'),
                  controller: _pitch,
                  minLines: 3,
                  maxLines: 6,
                  maxLength: 1000,
                  decoration: InputDecoration(
                    labelText: context.tr('hire.w.pitch'),
                  ),
                  onChanged: (_) => setState(() {}),
                ),
                Wrap(
                  spacing: EcomsbdSpacing.sm,
                  runSpacing: EcomsbdSpacing.sm,
                  children: <Widget>[
                    OutlinedButton(
                      key: const ValueKey<String>('bid-ai'),
                      onPressed: () => unawaited(_aiPitch()),
                      child: Text(context.tr('hire.w.aiPitch')),
                    ),
                    FilledButton(
                      key: const ValueKey<String>('bid-submit'),
                      onPressed: _busy || !ready
                          ? null
                          : () => unawaited(_submit()),
                      child: Text(
                        context.tr(
                          _fixed ? 'hire.w.submitApply' : 'hire.w.submitBid',
                        ),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
      ],
    );
  }
}
