import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/money.dart';
import '../../data/hire/intel.dart';
import '../../data/hire/placements.dart';
import '../../data/hire/work.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../billing/fee_widgets.dart';
import '../../data/billing/models.dart';
import '../../design/components/fee_breakdown.dart';
import 'ad_placement.dart';
import 'growth_widgets.dart';
import 'hire_extras.dart';
import 'intel_widgets.dart';
import 'hire_page.dart';
import 'hire_screens.dart';

/// V6 WP-H2.5: the shop's hire campaigns (not the SMS campaigns).
class HireCampaignsScreen extends ConsumerWidget {
  const HireCampaignsScreen({super.key});

  Future<void> _push(BuildContext context, Widget screen) => Navigator.of(
    context,
  ).push(MaterialPageRoute<void>(builder: (_) => screen));

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final campaigns = ref.watch(hireCampaignsProvider);
    return HirePage(
      title: context.tr('hire.w.campaigns'),
      description: context.tr('hire.w.campaignsHint'),
      children: <Widget>[
        Wrap(
          spacing: EcomsbdSpacing.sm,
          runSpacing: EcomsbdSpacing.sm,
          children: <Widget>[
            FilledButton.icon(
              key: const ValueKey<String>('campaign-new'),
              onPressed: () =>
                  unawaited(_push(context, const NewHireCampaignScreen())),
              icon: const Icon(Icons.add_rounded),
              label: Text(context.tr('hire.w.newCampaign')),
            ),
            OutlinedButton(
              onPressed: () => unawaited(_push(context, const HiresScreen())),
              child: Text(context.tr('hire.w.hires')),
            ),
          ],
        ),
        ...campaigns.when(
          data: (rows) => rows.isEmpty
              ? <Widget>[
                  GlassCard(
                    child: EmptyState(
                      icon: Icons.campaign_outlined,
                      title: context.tr('hire.w.noCampaigns'),
                      message: '',
                    ),
                  ),
                ]
              : <Widget>[
                  for (final c in rows)
                    GlassCard(
                      child: InkWell(
                        key: ValueKey<String>('campaign-${c['id']}'),
                        onTap: () => unawaited(
                          _push(
                            context,
                            CampaignBidsScreen(campaignId: c['id'] as String),
                          ),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: <Widget>[
                            Text(
                              c['title'] as String,
                              style: Theme.of(context).textTheme.titleMedium,
                            ),
                            HireLine(
                              context.tr('hire.w.state.${c['state']}'),
                              taka((c['budget_paisa'] as num).toInt()),
                            ),
                            HireLine(
                              context.tr('hire.w.applyUntil'),
                              dhakaDay(c['apply_until'] as String),
                            ),
                          ],
                        ),
                      ),
                    ),
                ],
          loading: () => const <Widget>[
            Center(child: EcomsLogoLoader(size: 72)),
          ],
          error: (error, _) => <Widget>[
            GlassCard(child: Text(errorText(error))),
          ],
        ),
      ],
    );
  }
}

/// Said before a brief goes out: this shop cannot hire for paid work yet, why, and
/// from when it can (as on the web).
class HiringNotice extends ConsumerWidget {
  const HiringNotice({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final hiring = ref.watch(hiringProvider).valueOrNull;
    final problem = hiring?['problem'] as String?;
    if (problem == null) return const SizedBox.shrink();
    final from = hiring?['hire_from'] as String?;
    return GlassCard(
      key: const ValueKey<String>('hiring-notice'),
      child: Text(
        <String>[
          context.tr('hire.w.notYet'),
          context.tr('hire.w.problem.$problem'),
          if (from != null)
            context.tr('hire.w.notYetFrom', <String, Object?>{
              'date': dhakaDay(from),
            }),
          context.tr('hire.w.notYetCommission'),
        ].join(' '),
      ),
    );
  }
}

const _liveStates = <String>[
  'DRAFT',
  'PENDING_REVIEW',
  'OPEN',
  'REVIEWING',
  'RUNNING',
];

const _steps = <String>['product', 'objective', 'formats', 'budget', 'brief'];
const _objectives = <String>['AWARENESS', 'TRAFFIC', 'SALES'];

/// The wizard on the phone: the same five steps as the web, bidding briefs.
class NewHireCampaignScreen extends ConsumerStatefulWidget {
  const NewHireCampaignScreen({super.key});

  @override
  ConsumerState<NewHireCampaignScreen> createState() =>
      _NewHireCampaignScreenState();
}

class _NewHireCampaignScreenState extends ConsumerState<NewHireCampaignScreen> {
  int _step = 0;
  String? _template;
  String _category = '';
  String _objective = 'AWARENESS';
  String _format = '';
  String? _position;

  /// The budget step's answer, so the format step can show the views it found.
  Json? _advice;
  final List<String> _platforms = <String>[];
  final List<String> _models = <String>['FLAT'];
  final _title = TextEditingController();
  final _budget = TextEditingController();
  final _perCreator = TextEditingController();
  final _messages = TextEditingController();
  List<Json> _templates = const <Json>[];
  List<Json> _formats = const <Json>[];
  List<Json> _categories = const <Json>[];
  Object? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void dispose() {
    _title.dispose();
    _budget.dispose();
    _perCreator.dispose();
    _messages.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    final repo = ref.read(hireWorkRepositoryProvider);
    try {
      final loaded = await Future.wait(<Future<List<Json>>>[
        repo.templates(),
        repo.formats(),
        repo.categories(),
      ]);
      if (!mounted) return;
      setState(() {
        _templates = loaded[0];
        _formats = loaded[1];
        _categories = loaded[2];
      });
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    }
  }

  void _useTemplate(String? key) {
    final chosen = _templates.where((t) => t['key'] == key).firstOrNull;
    setState(() {
      _template = chosen == null ? null : key;
      if (chosen == null) return;
      final bangla = activeAppLocale == AppLocale.bn;
      if (_title.text.isEmpty) {
        _title.text =
            (bangla ? chosen['name_bn'] : chosen['name_en']) as String;
      }
      _objective = chosen['objective'] as String;
      _format =
          ((chosen['formats'] as List<dynamic>?) ?? const <dynamic>[])
                  .firstOrNull
              as String? ??
          '';
      _position = null;
      _platforms
        ..clear()
        ..addAll(<String>[
          ...((chosen['platforms'] as List<dynamic>?) ?? const <dynamic>[])
              .take(1)
              .cast<String>(),
        ]);
      _messages.text =
          ((bangla ? chosen['key_messages_bn'] : chosen['key_messages_en'])
                  as List<dynamic>)
              .join('\n');
    });
  }

  int? _taka(String text) {
    final digits = normalizeDigits(text.replaceAll(',', '').trim());
    return RegExp(r'^\d{1,9}$').hasMatch(digits)
        ? int.parse(digits) * 100
        : null;
  }

  Json? get _formatRow =>
      _formats.where((f) => f['code'] == _format).firstOrNull;

  /// What stops this step (``hire.w.problem.*``), as on the web.
  List<String> get _problems {
    final budget = _taka(_budget.text);
    final each = _taka(_perCreator.text);
    final needsPlatform =
        ((_formatRow?['platforms'] as List<dynamic>?) ?? const <dynamic>[])
            .isNotEmpty;
    return switch (_step) {
      0 => <String>[
        if (_title.text.trim().length < 5) 'title',
        if (_category.isEmpty) 'category',
      ],
      2 => <String>[
        if (_format.isEmpty)
          'format'
        else if (needsPlatform && _platforms.isEmpty)
          'platforms',
      ],
      3 => <String>[
        if (budget == null) 'budget',
        if (each == null || (budget != null && each > budget)) 'perCreator',
        if (_models.isEmpty) 'models',
      ],
      4 => <String>[if (_lines.isEmpty) 'keyMessages'],
      _ => const <String>[],
    };
  }

  List<String> get _lines => _messages.text
      .split('\n')
      .map((l) => l.trim())
      .where((l) => l.isNotEmpty)
      .take(10)
      .toList();

  String _day(int days, {required bool end}) {
    final day = DateTime.now()
        .toUtc()
        .add(Duration(hours: 6, days: days))
        .toIso8601String()
        .substring(0, 10);
    return '${day}T${end ? '23:59:00' : '00:00:00'}+06:00';
  }

  /// The API has no position field: an agreed one is the brief's first message.
  String? get _placementLine => _position == null
      ? null
      : placementLine(
          _format,
          _position,
          bangla: activeAppLocale == AppLocale.bn,
        );

  /// The advised views, while the format and platforms are still the ones asked about.
  Json? get _views {
    final advice = _advice;
    final asked = (advice?['platforms'] as List<dynamic>?)?.join(',');
    return advice?['format'] == _format && asked == _platforms.join(',')
        ? (advice?['views'] as Json?)
        : null;
  }

  Future<void> _save({required bool publish}) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    final repo = ref.read(hireWorkRepositoryProvider);
    try {
      final made = await repo.createCampaign(<String, dynamic>{
        'title': _title.text.trim(),
        'category': _category,
        'objective': _objective,
        'items': <Json>[
          <String, dynamic>{'format': _format, 'platforms': _platforms},
        ],
        'pricing_mode': 'BIDDING',
        'pricing_models': _models,
        'budget_paisa': _taka(_budget.text),
        'per_creator_max_paisa': _taka(_perCreator.text),
        'key_messages': <String>[?_placementLine, ..._lines].take(10).toList(),
        'timeline': <String, dynamic>{
          'apply_until': _day(7, end: true),
          'draft_due': _day(14, end: true),
          'publish_from': _day(15, end: false),
          'publish_until': _day(25, end: true),
        },
        if (_template != null) 'template_key': _template,
      });
      if (publish) {
        try {
          await repo.campaignStep(made['id'] as String, 'publish');
        } on Object catch (error) {
          // The draft is saved: say why it is not out, and open that draft.
          if (mounted) showNotDone(context, error);
        }
      }
      ref.invalidate(hireCampaignsProvider);
      if (mounted) {
        unawaited(
          Navigator.of(context).pushReplacement(
            MaterialPageRoute<void>(
              builder: (_) =>
                  CampaignBidsScreen(campaignId: made['id'] as String),
            ),
          ),
        );
      }
    } on Object catch (error) {
      if (mounted) showNotDone(context, error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _check(
    String key,
    String label,
    bool value,
    ValueChanged<bool> onChanged,
  ) => Row(
    children: <Widget>[
      Checkbox(
        key: ValueKey<String>(key),
        value: value,
        onChanged: (v) => onChanged(v ?? false),
      ),
      Expanded(child: Text(label)),
    ],
  );

  @override
  Widget build(BuildContext context) {
    final bangla = activeAppLocale == AppLocale.bn;
    final problems = _problems;
    final last = _step == _steps.length - 1;
    final body = switch (_step) {
      0 => <Widget>[
        DropdownButton<String?>(
          isExpanded: true,
          value: _template,
          hint: Text(context.tr('hire.w.template')),
          items: <DropdownMenuItem<String?>>[
            DropdownMenuItem<String?>(
              child: Text(context.tr('hire.w.noTemplate')),
            ),
            for (final t in _templates)
              DropdownMenuItem<String?>(
                value: t['key'] as String,
                child: Text(
                  (bangla ? t['name_bn'] : t['name_en']) as String,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
          ],
          onChanged: _useTemplate,
        ),
        TextField(
          key: const ValueKey<String>('campaign-title'),
          controller: _title,
          decoration: InputDecoration(labelText: context.tr('hire.w.title')),
          onChanged: (_) => setState(() {}),
        ),
        DropdownButton<String>(
          key: const ValueKey<String>('campaign-category'),
          isExpanded: true,
          value: _category.isEmpty ? null : _category,
          hint: Text(context.tr('hire.w.category')),
          items: <DropdownMenuItem<String>>[
            for (final c in _categories)
              DropdownMenuItem<String>(
                value: c['slug'] as String,
                child: Text(
                  (bangla ? c['name_bn'] : c['name_en']) as String,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
          ],
          onChanged: (v) => setState(() => _category = v ?? ''),
        ),
      ],
      1 => <Widget>[
        for (final o in _objectives)
          _check(
            'objective-$o',
            context.tr('hire.w.objective.$o'),
            _objective == o,
            (_) => setState(() => _objective = o),
          ),
      ],
      2 => <Widget>[
        DropdownButton<String>(
          key: const ValueKey<String>('campaign-format'),
          isExpanded: true,
          value: _format.isEmpty ? null : _format,
          hint: Text(context.tr('hire.w.model')),
          items: <DropdownMenuItem<String>>[
            for (final f in _formats)
              DropdownMenuItem<String>(
                value: f['code'] as String,
                child: Text(
                  (bangla ? f['name_bn'] : f['name_en']) as String,
                  overflow: TextOverflow.ellipsis,
                ),
              ),
          ],
          onChanged: (v) => setState(() {
            _format = v ?? '';
            _position = null;
            _platforms.clear();
          }),
        ),
        for (final p
            in ((_formatRow?['platforms'] as List<dynamic>?) ??
                    const <dynamic>[])
                .cast<String>())
          _check(
            'platform-$p',
            p,
            _platforms.contains(p),
            (on) =>
                setState(() => on ? _platforms.add(p) : _platforms.remove(p)),
          ),
        if (adFormats.containsKey(_format)) ...<Widget>[
          AdPositionField(
            format: _format,
            value: _position,
            onChanged: (v) => setState(() => _position = v),
          ),
          const SizedBox(height: EcomsbdSpacing.sm),
          AdPlacement(
            format: _format,
            position: _position,
            facts: true,
            lines: <String>[
              if (adFormats[_format]?.exposurePercent case final share?)
                context.tr('hire.i.exposure', <String, Object?>{'pct': share}),
              if (_views case final views?)
                '${context.tr('hire.i.budgetViews')}: '
                    '${context.tr('hire.i.span', <String, Object?>{'low': views['p10'], 'high': views['p90'], 'mid': views['median']})}',
            ],
          ),
        ],
      ],
      3 => <Widget>[
        Text(context.tr('hire.w.models')),
        for (final m
            in ((_formatRow?['pricing'] as List<dynamic>?) ??
                    const <dynamic>['FLAT'])
                .cast<String>()
                .where((m) => m != 'HYBRID' && m != 'CPA'))
          _check(
            'model-$m',
            context.tr('hire.model.$m'),
            _models.contains(m),
            (on) => setState(() => on ? _models.add(m) : _models.remove(m)),
          ),
        TextField(
          key: const ValueKey<String>('campaign-budget'),
          controller: _budget,
          keyboardType: TextInputType.number,
          decoration: InputDecoration(labelText: context.tr('hire.w.budget')),
          onChanged: (_) => setState(() {}),
        ),
        TextField(
          key: const ValueKey<String>('campaign-per-creator'),
          controller: _perCreator,
          keyboardType: TextInputType.number,
          decoration: InputDecoration(
            labelText: context.tr('hire.w.perCreator'),
          ),
          onChanged: (_) => setState(() {}),
        ),
        BudgetAdviceCard(
          onAdvice: (got) => setState(() => _advice = got),
          body: budgetAdviceBody(
            budgetPaisa: _taka(_budget.text),
            format: _format,
            platforms: _platforms,
            category: _category,
          ),
        ),
      ],
      _ => <Widget>[
        TextField(
          key: const ValueKey<String>('campaign-messages'),
          controller: _messages,
          minLines: 3,
          maxLines: 6,
          decoration: InputDecoration(
            labelText: context.tr('hire.w.keyMessages'),
          ),
          onChanged: (_) => setState(() {}),
        ),
        Text(
          context.tr('hire.w.disclosure'),
          style: Theme.of(context).textTheme.bodySmall,
        ),
      ],
    };
    return HirePage(
      title: context.tr('hire.w.newCampaign'),
      description:
          '${_step + 1}/${_steps.length} · ${context.tr('hire.w.step.${_steps[_step]}')}',
      children: <Widget>[
        if (_error != null) GlassCard(child: Text(errorText(_error!))),
        const HiringNotice(),
        GlassCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              ...body,
              for (final p in problems)
                Text(
                  context.tr('hire.w.problem.$p'),
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
              const SizedBox(height: EcomsbdSpacing.sm),
              Wrap(
                spacing: EcomsbdSpacing.sm,
                runSpacing: EcomsbdSpacing.sm,
                children: <Widget>[
                  if (_step > 0)
                    OutlinedButton(
                      onPressed: () => setState(() => _step -= 1),
                      child: Text(context.tr('hire.w.back')),
                    ),
                  if (!last)
                    FilledButton(
                      key: const ValueKey<String>('campaign-next'),
                      onPressed: problems.isEmpty
                          ? () => setState(() => _step += 1)
                          : null,
                      child: Text(context.tr('hire.w.next')),
                    )
                  else ...<Widget>[
                    OutlinedButton(
                      onPressed: _busy || problems.isNotEmpty
                          ? null
                          : () => unawaited(_save(publish: false)),
                      child: Text(context.tr('hire.w.saveDraft')),
                    ),
                    FilledButton(
                      key: const ValueKey<String>('campaign-publish'),
                      onPressed: _busy || problems.isNotEmpty
                          ? null
                          : () => unawaited(_save(publish: true)),
                      child: Text(context.tr('hire.w.publish')),
                    ),
                  ],
                ],
              ),
            ],
          ),
        ),
      ],
    );
  }
}

/// One campaign's sealed bids: shortlist, counter, decline, hire.
class CampaignBidsScreen extends ConsumerStatefulWidget {
  const CampaignBidsScreen({required this.campaignId, super.key});

  final String campaignId;

  @override
  ConsumerState<CampaignBidsScreen> createState() => _CampaignBidsScreenState();
}

class _CampaignBidsScreenState extends ConsumerState<CampaignBidsScreen> {
  Json? _campaign;
  List<Json> _bids = const <Json>[];
  String _sort = 'value';
  Object? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    final repo = ref.read(hireWorkRepositoryProvider);
    try {
      final campaign = await repo.campaign(widget.campaignId);
      final bids = await repo.bids(widget.campaignId, sort: _sort);
      if (mounted) {
        setState(() {
          _campaign = campaign;
          _bids = bids;
        });
      }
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
      await _load();
    } on Object catch (error) {
      if (mounted) showNotDone(context, error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _act(Json bid, String action) async {
    final repo = ref.read(hireWorkRepositoryProvider);
    final id = bid['id'] as String;
    if (action == 'hire') return _hire(bid);
    if (action == 'counter') return _counter(bid);
    return _run(() => repo.bidStep(id, action));
  }

  Future<void> _counter(Json bid) async {
    final price = TextEditingController();
    final taka = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(context.tr('hire.w.action.counter')),
        content: TextField(
          key: const ValueKey<String>('counter-price'),
          controller: price,
          keyboardType: TextInputType.number,
          decoration: InputDecoration(
            labelText: context.tr('hire.w.counterPrice'),
          ),
        ),
        actions: <Widget>[
          FilledButton(
            key: const ValueKey<String>('counter-send'),
            onPressed: () => Navigator.of(context).pop(price.text),
            child: Text(context.tr('hire.w.send')),
          ),
        ],
      ),
    );
    price.dispose();
    final digits = normalizeDigits((taka ?? '').trim());
    if (!RegExp(r'^\d{1,9}$').hasMatch(digits)) return;
    await _run(
      () => ref
          .read(hireWorkRepositoryProvider)
          .bidStep(
            bid['id'] as String,
            'counter',
            body: <String, dynamic>{
              'terms': <String, dynamic>{
                'model': 'FLAT',
                'price_paisa': int.parse(digits) * 100,
              },
            },
          ),
    );
  }

  Future<void> _hire(Json bid) async {
    final repo = ref.read(hireWorkRepositoryProvider);
    Json quote;
    try {
      quote = await repo.quote(bid['id'] as String);
    } on Object catch (error) {
      if (mounted) showNotDone(context, error);
      return;
    }
    if (!mounted) return;
    final protection = quote['protection'] as String?;
    var consent = false;
    final go = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      builder: (context) => StatefulBuilder(
        builder: (context, setSheet) => SingleChildScrollView(
          padding: EdgeInsets.fromLTRB(
            EcomsbdSpacing.page,
            EcomsbdSpacing.page,
            EcomsbdSpacing.page,
            EcomsbdSpacing.page + MediaQuery.viewInsetsOf(context).bottom,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              FeeBreakdown(
                view: FeeView.fromHireQuote(quote),
                children: dealOffers(
                  locked: Offer.maybe(quote['locked']),
                  context: <String, dynamic>{
                    'place': 'DEAL',
                    'deal_type': 'HIRE',
                    'amount_paisa': (quote['funding_paisa'] as num).toInt(),
                  },
                  // The offer changes the numbers: read the quote again.
                  onChanged: () => unawaited(
                    repo
                        .quote(bid['id'] as String)
                        .then((fresh) {
                          if (context.mounted) setSheet(() => quote = fresh);
                        })
                        .catchError((Object _) {}),
                  ),
                ),
              ),
              if (quote['problem'] != null)
                Text(context.tr('hire.w.problem.${quote['problem']}')),
              if (protection != null)
                Text(context.tr('hire.w.protection.$protection')),
              if (protection == 'DIRECT_UNPROTECTED')
                Row(
                  children: <Widget>[
                    Checkbox(
                      value: consent,
                      onChanged: (v) => setSheet(() => consent = v ?? false),
                    ),
                    Expanded(child: Text(context.tr('hire.w.unprotectedOk'))),
                  ],
                ),
              FilledButton(
                key: const ValueKey<String>('hire-confirm'),
                onPressed:
                    quote['problem'] != null ||
                        (protection == 'DIRECT_UNPROTECTED' && !consent)
                    ? null
                    : () => Navigator.of(context).pop(true),
                child: Text(context.tr('hire.w.confirmHire')),
              ),
            ],
          ),
        ),
      ),
    );
    if (go != true) return;
    await _run(() async {
      final made = await repo.bidStep(
        bid['id'] as String,
        'accept',
        body: <String, dynamic>{'accept_unprotected': consent},
      );
      ref.invalidate(hireListProvider);
      if (mounted) {
        unawaited(
          Navigator.of(context).push(
            MaterialPageRoute<void>(
              builder: (_) => HireScreen(hireId: made['id'] as String),
            ),
          ),
        );
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final campaign = _campaign;
    final text = Theme.of(context).textTheme;
    return HirePage(
      title: campaign?['title'] as String? ?? context.tr('hire.w.bids'),
      description: campaign == null
          ? null
          : '${context.tr('hire.w.state.${campaign['state']}')} · '
                '${context.tr('hire.w.bidsUntil', <String, Object?>{'date': dhakaDay(campaign['apply_until'] as String)})}',
      children: <Widget>[
        if (_error != null) GlassCard(child: Text(errorText(_error!))),
        if (_liveStates.contains(campaign?['state'])) const HiringNotice(),
        if (campaign != null && campaign['state'] == 'DRAFT')
          FilledButton(
            onPressed: _busy
                ? null
                : () => unawaited(
                    _run(
                      () => ref
                          .read(hireWorkRepositoryProvider)
                          .campaignStep(widget.campaignId, 'publish'),
                    ),
                  ),
            child: Text(context.tr('hire.w.publish')),
          ),
        if (campaign != null && _bids.isEmpty)
          GlassCard(
            child: EmptyState(
              icon: Icons.gavel_outlined,
              title: context.tr('hire.w.noBids'),
              message: '',
            ),
          ),
        if (_bids.length > 1) ...<Widget>[
          if (campaign != null && campaign['pricing_mode'] != 'SWARM')
            TeamSuggestionCard(campaignId: widget.campaignId),
          DropdownButton<String>(
            key: const ValueKey<String>('bid-sort'),
            isExpanded: true,
            value: _sort,
            items: <DropdownMenuItem<String>>[
              for (final s in bidSorts)
                DropdownMenuItem<String>(
                  value: s,
                  child: Text(context.tr('hire.i.sort.$s')),
                ),
            ],
            onChanged: (v) {
              if (v == null) return;
              setState(() => _sort = v);
              unawaited(_load());
            },
          ),
        ],
        for (final bid in _bids)
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                Text(
                  ((bid['creator'] as Json?)?['display_name'] ?? '') as String,
                  style: text.titleMedium,
                ),
                HireLine(
                  context.tr('hire.w.bidState.${bid['state']}'),
                  termsLine(bid['terms'] as Json, taka),
                ),
                if (bid['prediction'] is Json)
                  PredictionLine(prediction: bid['prediction'] as Json)
                else
                  HireLine(
                    context.tr('hire.i.views'),
                    context.tr('hire.w.prediction'),
                  ),
                if (openBids.contains(bid['state']))
                  ValueLine(value: bid['value'] as Json?),
                HireLine(
                  context.tr('hire.w.delivery', <String, Object?>{
                    'date': bid['delivery_date'],
                  }),
                  context.tr('hire.w.revisions', <String, Object?>{
                    'n': bid['revisions'],
                  }),
                ),
                Text(bid['pitch'] as String? ?? '', style: text.bodySmall),
                Wrap(
                  spacing: EcomsbdSpacing.sm,
                  runSpacing: EcomsbdSpacing.sm,
                  children: <Widget>[
                    for (final action in bidActions(bid))
                      OutlinedButton(
                        key: ValueKey<String>('bid-${bid['id']}-$action'),
                        onPressed: _busy
                            ? null
                            : () => unawaited(_act(bid, action)),
                        child: Text(context.tr('hire.w.action.$action')),
                      ),
                  ],
                ),
              ],
            ),
          ),
        if (campaign?['pricing_mode'] == 'SWARM' &&
            const <String>['DRAFT', 'OPEN'].contains(campaign?['state']))
          TeamSuggestionCard(
            campaignId: widget.campaignId,
            canInvite: campaign?['accepting'] == true,
          ),
        if (const <String>['DRAFT', 'OPEN'].contains(campaign?['state']))
          RecommendedCreatorsCard(campaignId: widget.campaignId),
        if (campaign != null &&
            campaign['state'] != 'DRAFT' &&
            campaign['swarm'] is Json)
          SwarmSlotsCard(
            campaignId: widget.campaignId,
            swarm: campaign['swarm'] as Json,
          ),
        if (campaign != null && campaign['state'] != 'DRAFT')
          CampaignResultsCard(campaignId: widget.campaignId),
      ],
    );
  }
}
