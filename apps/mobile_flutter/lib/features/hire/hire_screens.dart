import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/hire/placements.dart';
import '../../data/hire/work.dart';
import '../../data/market/deals.dart' show shareLink;
import '../../data/market/money.dart';
import '../../design/components/states.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../billing/fee_widgets.dart';
import '../market_money/paid_fields.dart';
import 'ad_placement.dart';
import 'brief_lines.dart';
import 'deliverable_card.dart';
import 'growth_widgets.dart';
import 'hire_extras.dart';
import 'hire_page.dart';
import 'overlay_studio_screen.dart';
import 'review_card.dart';

/// V6 WP-H2.5: hires grouped by what happens next (shop "Hires", creator "My hires").
class HiresScreen extends ConsumerWidget {
  const HiresScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final hires = ref.watch(hireListProvider);
    final creator = ref.watch(creatorHireProvider);
    return HirePage(
      title: context.tr(creator ? 'hire.w.myHires' : 'hire.w.hires'),
      description: context.tr(
        creator ? 'hire.w.myHiresHint' : 'hire.w.hiresHint',
      ),
      children: hires.when(
        data: (rows) => rows.isEmpty
            ? <Widget>[
                GlassCard(
                  child: EmptyState(
                    icon: Icons.work_outline_rounded,
                    title: context.tr('hire.w.noHires'),
                    message: '',
                  ),
                ),
              ]
            : <Widget>[
                for (final group in hireGroups)
                  if (rows.any((h) => hireGroup(h.state) == group))
                    GlassCard(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: <Widget>[
                          Text(
                            context.tr('hire.w.group.$group'),
                            style: Theme.of(context).textTheme.titleMedium,
                          ),
                          for (final h in rows.where(
                            (h) => hireGroup(h.state) == group,
                          ))
                            _HireTile(hire: h),
                        ],
                      ),
                    ),
              ],
        loading: () => const <Widget>[Center(child: EcomsLogoLoader(size: 72))],
        error: (error, _) => <Widget>[GlassCard(child: Text(errorText(error)))],
      ),
    );
  }
}

class _HireTile extends StatelessWidget {
  const _HireTile({required this.hire});

  final HireRow hire;

  @override
  Widget build(BuildContext context) {
    final due = hire.respondBy ?? hire.fundBy;
    return InkWell(
      key: ValueKey<String>('hire-${hire.id}'),
      onTap: () => unawaited(
        Navigator.of(context).push(
          MaterialPageRoute<void>(builder: (_) => HireScreen(hireId: hire.id)),
        ),
      ),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: EcomsbdSpacing.sm),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(hire.title, style: Theme.of(context).textTheme.bodyLarge),
            Text(
              '${context.tr('hire.w.hireState.${hire.state}')} · '
              '${context.tr('hire.w.with', <String, Object?>{'name': hire.counterpart})}'
              '${due == null ? '' : ' · ${timeLeft(context, due)}'}',
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ],
        ),
      ),
    );
  }
}

/// One hire for either side: money, the next step, payments between the two.
class HireScreen extends ConsumerStatefulWidget {
  const HireScreen({required this.hireId, super.key});

  final String hireId;

  @override
  ConsumerState<HireScreen> createState() => _HireScreenState();
}

class _HireScreenState extends ConsumerState<HireScreen> {
  HireRow? _hire;
  Object? _error;
  bool _busy = false;
  bool _consent = false;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<void> _load() async {
    try {
      final hire = await ref
          .read(hireWorkRepositoryProvider)
          .hire(widget.hireId);
      if (mounted) setState(() => _hire = hire);
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    }
  }

  /// Whether it was saved.
  Future<bool> _run(Future<HireRow> Function() work) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final hire = await work();
      ref.invalidate(hireListProvider);
      if (mounted) setState(() => _hire = hire);
      return true;
    } on Object catch (error) {
      if (mounted) showNotDone(context, error);
      return false;
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _act(String action) {
    final repo = ref.read(hireWorkRepositoryProvider);
    final id = widget.hireId;
    return switch (action) {
      'accept' => _run(
        () => repo.hireStep(id, 'accept', <String, dynamic>{
          'accept_unprotected': _consent,
        }),
      ),
      'decline' => _run(() => repo.hireStep(id, 'decline')),
      'fund' => _run(() => repo.hireStep(id, 'fund')),
      _ => _run(() => repo.hireStep(id, 'cancel')),
    };
  }

  @override
  Widget build(BuildContext context) {
    final hire = _hire;
    if (hire == null) {
      return HirePage(
        title: context.tr('hire.w.hires'),
        children: <Widget>[
          if (_error != null)
            GlassCard(child: Text(errorText(_error!)))
          else
            const Center(child: EcomsLogoLoader(size: 72)),
        ],
      );
    }
    final text = Theme.of(context).textTheme;
    final placement = hirePlacement(
      hire.json['format'] as String?,
      hire.json['brief'],
    );
    final brief = briefText(hire.json['brief'], placed: placement != null);
    final reviews = HireReviewCard(
      hireId: widget.hireId,
      side: hire.json['side'] as String? ?? 'CREATOR',
      review: hire.json['review'] as Json?,
      onChanged: () => unawaited(_load()),
    );
    return HirePage(
      title: hire.title,
      description: context.tr('hire.w.with', <String, Object?>{
        'name': hire.counterpart,
      }),
      children: <Widget>[
        if (_error != null) GlassCard(child: Text(errorText(_error!))),
        if (HireReviewCard.waits(hire.json['review'] as Json?)) reviews,
        GlassCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: <Widget>[
              Text(
                context.tr('hire.w.hireState.${hire.state}'),
                style: text.titleMedium,
              ),
              HireLine(context.tr('hire.w.model'), termsLine(hire.terms, taka)),
              if (hire.seller)
                MadeDealFee(
                  dealId: hire.id,
                  creatorPaisa: hire.fundingPaisa,
                  feePaisa: hire.feePaisa,
                  discountPaisa: hire.feeDiscountPaisa,
                  promotionId: hire.promotionId,
                )
              else
                HireLine(context.tr('hire.w.youGet'), taka(hire.netMaxPaisa)),
              if (hire.respondBy != null)
                HireLine(
                  context.tr('hire.w.respondBy', <String, Object?>{
                    'date': dhakaDay(hire.respondBy!),
                  }),
                  timeLeft(context, hire.respondBy!),
                ),
              if (hire.fundBy != null)
                HireLine(
                  context.tr('hire.w.fundBy', <String, Object?>{
                    'date': dhakaDay(hire.fundBy!),
                  }),
                  timeLeft(context, hire.fundBy!),
                ),
              HireLine(
                context.tr('hire.w.draftDueAt', <String, Object?>{
                  'date': dhakaDay(hire.draftDueAt),
                }),
                const <String>['live', 'ended'].contains(hireGroup(hire.state))
                    ? ''
                    : timeLeft(context, hire.draftDueAt),
              ),
              if (hire.publishFrom != null && hire.publishBy != null)
                Text(
                  context.tr('hire.w.publishWindow', <String, Object?>{
                    'from': dhakaDay(hire.publishFrom!),
                    'to': dhakaDay(hire.publishBy!),
                  }),
                  style: text.bodySmall,
                ),
              const SizedBox(height: EcomsbdSpacing.sm),
              Text(
                context.tr('hire.w.protection.${hire.protection}'),
                style: text.bodySmall?.copyWith(
                  color: hire.unprotected
                      ? Theme.of(context).colorScheme.error
                      : null,
                ),
              ),
              if (hire.endReason case final String reason)
                Text(reason, style: text.bodySmall),
              if (placement != null) ...<Widget>[
                const SizedBox(height: EcomsbdSpacing.md),
                AdPlacement(
                  format: placement.format,
                  position: placement.position,
                ),
              ],
            ],
          ),
        ),
        if (brief != null)
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                Text(context.tr('hire.w.brief'), style: text.titleMedium),
                const SizedBox(height: EcomsbdSpacing.sm),
                BriefLines(brief: brief),
              ],
            ),
          ),
        if (hire.actions.isNotEmpty)
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                if (hire.unprotected && hire.actions.contains('accept'))
                  Row(
                    children: <Widget>[
                      Checkbox(
                        key: const ValueKey<String>('hire-consent'),
                        value: _consent,
                        onChanged: (v) => setState(() => _consent = v ?? false),
                      ),
                      Expanded(child: Text(context.tr('hire.w.unprotectedOk'))),
                    ],
                  ),
                Wrap(
                  spacing: EcomsbdSpacing.sm,
                  runSpacing: EcomsbdSpacing.sm,
                  children: <Widget>[
                    for (final action in hire.actions)
                      action == 'accept' || action == 'fund'
                          ? FilledButton(
                              key: ValueKey<String>('hire-$action'),
                              onPressed:
                                  _busy ||
                                      (action == 'accept' &&
                                          hire.unprotected &&
                                          !_consent)
                                  ? null
                                  : () => unawaited(_act(action)),
                              child: Text(context.tr('hire.w.action.$action')),
                            )
                          : OutlinedButton(
                              key: ValueKey<String>('hire-$action'),
                              onPressed: _busy
                                  ? null
                                  : () => unawaited(_act(action)),
                              child: Text(context.tr('hire.w.action.$action')),
                            ),
                  ],
                ),
              ],
            ),
          ),
        DeliverableCard(
          key: ValueKey<String>('deliverable-${hire.json['version']}'),
          hire: hire,
          busy: _busy,
          onStep: (path, body) => _run(
            () => ref
                .read(hireWorkRepositoryProvider)
                .hireStep(widget.hireId, path, body),
          ),
        ),
        ResultCardSection(
          key: ValueKey<String>('card-${hire.json['result_card']}'),
          hire: hire,
          onChanged: () => unawaited(_load()),
        ),
        if (!HireReviewCard.waits(hire.json['review'] as Json?)) reviews,
        HireDisputeCard(
          key: ValueKey<String>('dispute-${hire.json['version']}'),
          hire: hire,
          busy: _busy,
          onStep: (path, body) => _run(
            () => ref
                .read(hireWorkRepositoryProvider)
                .hireStep(widget.hireId, path, body),
          ),
        ),
        if (hire.milestones.isNotEmpty)
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                Text(context.tr('hire.w.milestones'), style: text.titleMedium),
                for (final m in hire.milestones)
                  _Payment(
                    key: ValueKey<Object?>(m['id']),
                    hire: hire,
                    milestone: m,
                    busy: _busy,
                    onStep: (path, body) => _run(
                      () => ref
                          .read(hireWorkRepositoryProvider)
                          .hireStep(widget.hireId, path, body),
                    ),
                  ),
              ],
            ),
          ),
        if (hire.linkCode != null || hire.promoCode != null)
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                if (hire.linkCode != null)
                  // Opening it would count as a click: a tap copies it, ready
                  // to paste under the post.
                  HireLink(
                    context.tr('hire.w.link'),
                    shareLink(hire.linkCode!),
                    copy: true,
                  ),
                if (hire.promoCode != null)
                  HireLine(context.tr('hire.w.code'), hire.promoCode!),
                if (hire.linkCode != null)
                  Align(
                    alignment: Alignment.centerLeft,
                    child: TextButton(
                      key: const ValueKey<String>('hire-overlays'),
                      onPressed: () => unawaited(
                        Navigator.of(context).push(
                          MaterialPageRoute<void>(
                            builder: (_) => OverlayStudioScreen(
                              hireId: hire.id,
                              format: hire.format,
                            ),
                          ),
                        ),
                      ),
                      child: Text(context.tr('ov.open')),
                    ),
                  ),
              ],
            ),
          ),
        if (hire.timeline.isNotEmpty)
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                Text(context.tr('hire.w.timeline'), style: text.titleMedium),
                for (final e in hire.timeline)
                  HireLine(
                    dhakaDay(e['at'] as String),
                    context.tr('hire.w.hireState.${e['to']}'),
                  ),
              ],
            ),
          ),
      ],
    );
  }
}

/// One payment between the two: its state, where to send it, what was sent.
class _Payment extends StatefulWidget {
  const _Payment({
    required this.hire,
    required this.milestone,
    required this.busy,
    required this.onStep,
    super.key,
  });

  final HireRow hire;
  final Json milestone;
  final bool busy;
  final Future<bool> Function(String path, Json body) onStep;

  @override
  State<_Payment> createState() => _PaymentState();
}

class _PaymentState extends State<_Payment> {
  final _trx = TextEditingController();
  String? _method;

  @override
  void dispose() {
    _trx.dispose();
    super.dispose();
  }

  Future<void> _act(String action) async {
    final path = 'milestones/${widget.milestone['id']}';
    if (action != 'paid') {
      await widget.onStep('$path/received', <String, dynamic>{
        'received': action == 'received',
      });
      return;
    }
    final saved = await widget.onStep('$path/paid', <String, dynamic>{
      'trx_ref': paidRef(_method, _trx.text),
    });
    if (!saved || !mounted) return;
    setState(() => _method = null);
    _trx.clear();
  }

  @override
  Widget build(BuildContext context) {
    final hire = widget.hire;
    final m = widget.milestone;
    final text = Theme.of(context).textTheme;
    final actions = milestoneActions(
      m['state'] as String,
      iPay: m['i_pay'] == true,
    );
    final trx = m['trx_ref'] as String?;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        HireLine(
          '${context.tr('hire.w.milestone.${m['kind']}')} · ${taka((m['amount_paisa'] as num).toInt())}',
          context.tr('hire.w.mState.${m['state']}'),
        ),
        if (trx != null && trx.isNotEmpty)
          Text(paidLine(trx), style: text.bodySmall),
        if (actions.contains('paid')) ...<Widget>[
          if (m['refused_at'] != null)
            Text(
              context.tr('hire.w.notArrived'),
              style: text.bodySmall?.copyWith(
                color: Theme.of(context).colorScheme.error,
              ),
            ),
          if (hire.seller && hire.asksToPay)
            Text(
              hire.payTo == null
                  ? context.tr('money.payToMissing')
                  : context.tr('money.payTo', <String, Object?>{
                      'to': payToLine(hire.payTo),
                    }),
              style: text.bodyLarge,
            ),
          if (!hire.seller)
            Text(context.tr('hire.w.returnTo'), style: text.bodySmall),
          PaidFields(
            method: _method,
            onMethod: (value) => setState(() => _method = value),
            reference: _trx,
          ),
          const SizedBox(height: EcomsbdSpacing.sm),
        ],
        Wrap(
          spacing: EcomsbdSpacing.sm,
          children: <Widget>[
            for (final action in actions)
              OutlinedButton(
                key: ValueKey<String>('milestone-$action'),
                onPressed: widget.busy || (action == 'paid' && _method == null)
                    ? null
                    : () => unawaited(_act(action)),
                child: Text(context.tr('hire.w.action.$action')),
              ),
          ],
        ),
      ],
    );
  }
}
