import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../core/money.dart';
import '../../data/billing/billing_providers.dart';
import '../../data/billing/manual_payment.dart';
import '../../data/billing/models.dart';
import '../../data/billing/plans.dart';
import '../../design/components/badges.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../market_v2/mv_ui.dart';
import '../shared/data_state.dart';
import 'fee_widgets.dart';
import 'workstation_screen.dart';

/// Plans on the Workstation page (PLANS_PROMPT.md Q3): Free, Growth and Pro from the
/// Pricing Book, the shop's plan, the yearly switch, the Growth trial and the calculator.
///
/// The Play build never sends anyone to an outside payment: until Play subscriptions are
/// live it says "Subscribe on web", with no link.
class PlansCard extends ConsumerStatefulWidget {
  const PlansCard({super.key});

  @override
  ConsumerState<PlansCard> createState() => _PlansCardState();
}

class _PlansCardState extends ConsumerState<PlansCard> {
  bool _yearly = false;
  Plan? _paying;
  bool _busy = false;
  String? _note;
  String? _failed;

  Future<void> _startTrial() async {
    setState(() {
      _busy = true;
      _failed = null;
    });
    try {
      await ref.read(billingRepositoryProvider).startTrial();
      if (!mounted) return;
      _note = context.tr('plan.trialStarted');
      ref
        ..invalidate(planOptionsProvider)
        ..invalidate(creditsProvider);
    } on ApiError catch (error) {
      if (mounted) _failed = error.displayMessage;
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final answer = ref.watch(planOptionsProvider);
    return Column(
      key: const ValueKey<String>('plans'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        SectionHeader(
          title: context.tr('plan.title'),
          subtitle: context.tr('plan.intro'),
        ),
        answer.when(
          skipLoadingOnReload: true,
          skipLoadingOnRefresh: true,
          loading: () => const SizedBox(height: 72),
          error: (error, _) => ErrorStateCard(
            error: error is ApiError ? error : ApiError.unexpected(error),
            onRetry: () => ref.invalidate(planOptionsProvider),
          ),
          data: _body,
        ),
      ],
    );
  }

  Widget _body(PlanOptions options) {
    final bangla = isBangla(context);
    final paying = _paying;
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Wrap(
            spacing: EcomsbdSpacing.sm,
            children: <Widget>[
              for (final yearly in const <bool>[false, true])
                ChoiceChip(
                  key: ValueKey<String>('plan-period-$yearly'),
                  label: Text(
                    context.tr(yearly ? 'plan.yearly' : 'plan.monthly'),
                  ),
                  selected: _yearly == yearly,
                  onSelected: (_) => setState(() => _yearly = yearly),
                ),
            ],
          ),
          const SizedBox(height: EcomsbdSpacing.sm),
          for (final plan in choosable(options.plans))
            _PlanTile(
              plan: plan,
              options: options,
              yearly: _yearly,
              onChoose: () => setState(() => _paying = plan),
            ),
          if (options.current != 'free' && options.periodEnd != null)
            CurrentPlan(options: options),
          ..._trial(options, bangla),
          if (paying != null && options.payWith == 'TRX_ID')
            PlanPayForm(
              key: ValueKey<String>('pay-${paying.code}-$_yearly'),
              plan: paying,
              yearly: _yearly,
              options: options,
            ),
          if (_note != null)
            Text(
              _note!,
              key: const ValueKey<String>('plan-note'),
              style: EcomsbdType.caption.copyWith(color: Tone.good.ink),
            ),
          if (_failed != null)
            Text(
              _failed!,
              style: EcomsbdType.caption.copyWith(color: Tone.bad.ink),
            ),
          const SizedBox(height: EcomsbdSpacing.md),
          Text(context.tr('plan.calcTitle'), style: EcomsbdType.bodyStrong),
          PlanCalc(
            plans: options.plans,
            startPaisa: options.dealValue30dPaisa > 0
                ? options.dealValue30dPaisa
                : calcDefaultPaisa,
            example: options.dealValue30dPaisa <= 0,
          ),
        ],
      ),
    );
  }

  List<Widget> _trial(PlanOptions options, bool bangla) {
    final plan = options.plans
        .where((item) => item.code == options.trialPlan)
        .firstOrNull;
    final reason = options.trialReason;
    if (plan == null ||
        options.trialDays <= 0 ||
        reason == 'NO_TRIAL' ||
        reason == 'ON_PLAN') {
      return const <Widget>[];
    }
    final label = context.tr('plan.trial', <String, Object?>{
      'name': plan.name(bangla: bangla),
      'days': options.trialDays,
    });
    if (reason == 'USED') {
      return <Widget>[
        Text(context.tr('plan.trialUsed'), style: EcomsbdType.caption),
      ];
    }
    if (reason == 'PHONE') {
      return <Widget>[
        Text(context.tr('plan.trialPhone'), style: EcomsbdType.caption),
        PhoneUnlock(
          offer: Offer(
            id: 'plan-trial',
            nameEn: label,
            nameBn: label,
            ruleEn: '',
            ruleBn: '',
          ),
          onDone: () => ref.invalidate(planOptionsProvider),
        ),
      ];
    }
    return <Widget>[
      const SizedBox(height: EcomsbdSpacing.sm),
      OutlinedButton(
        key: const ValueKey<String>('plan-trial'),
        onPressed: _busy || !options.trialAvailable
            ? null
            : () => unawaited(_startTrial()),
        child: Text(label),
      ),
    ];
  }
}

class _PlanTile extends StatelessWidget {
  const _PlanTile({
    required this.plan,
    required this.options,
    required this.yearly,
    required this.onChoose,
  });

  final Plan plan;
  final PlanOptions options;
  final bool yearly;
  final VoidCallback onChoose;

  @override
  Widget build(BuildContext context) {
    final mine = options.current == plan.code;
    final price = yearly ? plan.yearlyPaisa : plan.monthlyPaisa;
    return Container(
      key: ValueKey<String>('plan-${plan.code}'),
      margin: const EdgeInsets.only(bottom: EcomsbdSpacing.sm),
      padding: const EdgeInsets.all(EcomsbdSpacing.sm),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(12),
        border: Border.all(
          color: mine ? Tone.good.ink : EcomsbdColors.neutralSoft,
          width: mine ? 2 : 1,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Row(
            children: <Widget>[
              Expanded(
                child: Text(
                  plan.name(bangla: isBangla(context)),
                  style: EcomsbdType.bodyStrong,
                ),
              ),
              Text(
                price == 0
                    ? context.tr('plan.free')
                    : context.tr(
                        yearly ? 'plan.perYear' : 'plan.perMonth',
                        <String, Object?>{'price': context.taka(price)},
                      ),
                style: EcomsbdType.bodyStrong,
              ),
            ],
          ),
          Text(
            context.tr('plan.fee', <String, Object?>{
              'rate': percentOfBps(plan.feeBps),
            }),
          ),
          Text(
            context.tr('plan.sms', <String, Object?>{'n': plan.sms}),
            style: EcomsbdType.caption,
          ),
          _Perk(
            text: context.tr('plan.calls', <String, Object?>{'n': plan.calls}),
            open: options.callsOpen,
            why: 'plan.callsSoon',
          ),
          _Perk(
            text: context.tr('plan.ai', <String, Object?>{'n': plan.aiParse}),
            open: options.aiOpen,
            why: 'plan.aiSoon',
          ),
          if (plan.prioritySupport)
            Text(context.tr('plan.priority'), style: EcomsbdType.caption),
          const SizedBox(height: EcomsbdSpacing.xs),
          if (mine)
            Text(
              context.tr('plan.mine'),
              style: EcomsbdType.caption.copyWith(color: Tone.good.ink),
            )
          else if (!plan.free && options.payWith == 'TRX_ID') ...<Widget>[
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: FilledButton(
                key: ValueKey<String>('plan-choose-${plan.code}'),
                onPressed: options.available ? onChoose : null,
                child: Text(context.tr('plan.choose')),
              ),
            ),
            if (!options.available)
              Text(context.tr('plan.payOff'), style: EcomsbdType.caption),
          ] else if (!plan.free)
            // PLAY or WEB_ONLY: words only, no link (Google Play policy).
            Text(
              context.tr('plan.webOnly'),
              key: ValueKey<String>('plan-web-only-${plan.code}'),
              style: EcomsbdType.caption,
            ),
        ],
      ),
    );
  }
}

/// One line of a plan. What does not run for this shop yet is grey, "Soon", with why.
class _Perk extends StatelessWidget {
  const _Perk({required this.text, required this.open, required this.why});

  final String text;
  final bool open;
  final String why;

  @override
  Widget build(BuildContext context) {
    if (open) return Text(text, style: EcomsbdType.caption);
    final grey = EcomsbdType.caption.copyWith(color: EcomsbdColors.neutralInk);
    return Text(
      '$text · ${context.tr('plan.soon')}\n${context.tr(why)}',
      key: ValueKey<String>(why),
      style: grey,
    );
  }
}

class CurrentPlan extends StatelessWidget {
  const CurrentPlan({required this.options, super.key});

  final PlanOptions options;

  @override
  Widget build(BuildContext context) {
    final end = options.periodEnd!;
    final grace = options.graceUntil;
    return Column(
      key: const ValueKey<String>('plan-current'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        Text(
          context.tr(
            options.onTrial ? 'plan.trialEnds' : 'plan.ends',
            <String, Object?>{'date': formatDay(end)},
          ),
        ),
        if (grace != null && end.isBefore(DateTime.now()))
          Text(
            context.tr('plan.grace', <String, Object?>{
              'date': formatDay(grace),
            }),
            style: EcomsbdType.caption.copyWith(color: Tone.bad.ink),
          ),
        if (!options.onTrial && options.source != 'google_play')
          Text(
            context.tr('plan.noRenew', <String, Object?>{
              'date': formatDay(end),
            }),
            style: EcomsbdType.caption,
          ),
      ],
    );
  }
}

/// bKash / Nagad with a TrxID (direct builds only), as for packs.
class PlanPayForm extends ConsumerStatefulWidget {
  const PlanPayForm({
    required this.plan,
    required this.yearly,
    required this.options,
    super.key,
  });

  final Plan plan;
  final bool yearly;
  final PlanOptions options;

  @override
  ConsumerState<PlanPayForm> createState() => _PlanPayFormState();
}

class _PlanPayFormState extends ConsumerState<PlanPayForm> {
  final _payer = TextEditingController();
  final _trx = TextEditingController();
  late String _method = widget.options.accounts.isEmpty
      ? 'BKASH'
      : widget.options.accounts.first.method;
  bool _checked = false;
  bool _busy = false;
  String? _note;
  String? _failed;

  @override
  void dispose() {
    _payer.dispose();
    _trx.dispose();
    super.dispose();
  }

  Future<void> _pay() async {
    setState(() => _checked = true);
    if (!isBdMobile(_payer.text) || !isTrxId(_trx.text)) return;
    setState(() {
      _busy = true;
      _failed = null;
      _note = null;
    });
    try {
      await ref
          .read(billingRepositoryProvider)
          .payPlan(
            planCode: widget.plan.code,
            period: widget.yearly ? 'YEARLY' : 'MONTHLY',
            method: _method,
            payerNumber: _payer.text,
            trxId: _trx.text,
          );
      if (!mounted) return;
      _trx.clear();
      _checked = false;
      _note = context.tr('plan.paid');
      ref.invalidate(planOptionsProvider);
    } on ApiError catch (error) {
      if (!mounted) return;
      final key = manualPaymentRefusalKey(error.details);
      _failed = key == null ? error.displayMessage : context.tr(key);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final price = widget.yearly
        ? widget.plan.yearlyPaisa
        : widget.plan.monthlyPaisa;
    final methods = <String>{
      for (final account in widget.options.accounts) account.method,
    };
    return Column(
      key: const ValueKey<String>('plan-pay-form'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        const SizedBox(height: EcomsbdSpacing.sm),
        Text(
          context.tr('plan.pay', <String, Object?>{
            'name': widget.plan.name(bangla: isBangla(context)),
            'period': context.tr(
              widget.yearly ? 'plan.yearly' : 'plan.monthly',
            ),
          }),
          style: EcomsbdType.bodyStrong,
        ),
        Wrap(
          spacing: EcomsbdSpacing.sm,
          children: <Widget>[
            for (final method in methods)
              ChoiceChip(
                label: Text(context.tr(manualPaymentMethodKey(method))),
                selected: method == _method,
                onSelected: (_) => setState(() => _method = method),
              ),
          ],
        ),
        Text(
          context.tr('plan.sendTo', <String, Object?>{
            'amount': context.taka(price),
          }),
          key: const ValueKey<String>('plan-amount'),
        ),
        for (final account in widget.options.accounts)
          if (account.method == _method)
            SelectableText(
              account.label.isEmpty
                  ? account.number
                  : '${account.number} · ${account.label}',
              style: EcomsbdType.bodyStrong,
            ),
        TextField(
          key: const ValueKey<String>('plan.payer'),
          controller: _payer,
          keyboardType: TextInputType.phone,
          decoration: InputDecoration(
            labelText: context.tr('mp.payer'),
            errorText: _checked && !isBdMobile(_payer.text)
                ? context.tr('mp.invalidPayer')
                : null,
          ),
        ),
        TextField(
          key: const ValueKey<String>('plan.trx'),
          controller: _trx,
          textCapitalization: TextCapitalization.characters,
          autocorrect: false,
          decoration: InputDecoration(
            labelText: context.tr('mp.trx'),
            helperText: context.tr('mp.trxHint'),
            helperMaxLines: 3,
            errorText: _checked && !isTrxId(_trx.text)
                ? context.tr('mp.invalidTrx')
                : null,
          ),
        ),
        const SizedBox(height: EcomsbdSpacing.sm),
        FilledButton(
          key: const ValueKey<String>('plan.submit'),
          onPressed: _busy ? null : () => unawaited(_pay()),
          child: Text(context.tr('fee.pay')),
        ),
        if (_note != null)
          Text(
            _note!,
            key: const ValueKey<String>('plan-paid'),
            style: EcomsbdType.caption.copyWith(color: Tone.good.ink),
          ),
        if (_failed != null)
          Text(
            _failed!,
            style: EcomsbdType.caption.copyWith(color: Tone.bad.ink),
          ),
      ],
    );
  }
}

/// Which plan is cheapest at a monthly value of creator deals: price + fee.
class PlanCalc extends StatefulWidget {
  const PlanCalc({
    required this.plans,
    required this.startPaisa,
    required this.example,
    super.key,
  });

  final List<Plan> plans;
  final int startPaisa;
  final bool example;

  @override
  State<PlanCalc> createState() => _PlanCalcState();
}

class _PlanCalcState extends State<PlanCalc> {
  late final _input = TextEditingController(
    text: '${widget.startPaisa ~/ 100}',
  );

  @override
  void dispose() {
    _input.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final taka = int.tryParse(
      normalizeDigits(_input.text).replaceAll(RegExp('[^0-9]'), ''),
    );
    final deals = (taka ?? 0) * 100;
    final list = choosable(widget.plans);
    final best = bestPlan(list, deals);
    final bangla = isBangla(context);
    return Column(
      key: const ValueKey<String>('plan-calc'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        TextField(
          key: const ValueKey<String>('plan-calc-input'),
          controller: _input,
          keyboardType: TextInputType.number,
          onChanged: (_) => setState(() {}),
          decoration: InputDecoration(
            labelText: context.tr('plan.calcLabel'),
            helperText: context.tr(
              widget.example ? 'plan.calcExample' : 'plan.calcYours',
            ),
            helperMaxLines: 2,
          ),
        ),
        const SizedBox(height: EcomsbdSpacing.xs),
        for (final plan in list)
          Padding(
            key: ValueKey<String>('plan-calc-${plan.code}'),
            padding: const EdgeInsets.only(bottom: EcomsbdSpacing.xs),
            child: Row(
              children: <Widget>[
                Expanded(
                  child: Text(
                    '${plan.name(bangla: bangla)} · '
                    '${percentOfBps(plan.feeBps)}',
                  ),
                ),
                Text(
                  context.tr('plan.calcMonth', <String, Object?>{
                    'total': context.taka(plan.month(deals)),
                  }),
                  style: best?.code == plan.code
                      ? EcomsbdType.bodyStrong.copyWith(color: Tone.good.ink)
                      : EcomsbdType.body,
                ),
              ],
            ),
          ),
        if (best != null)
          Text(
            '${context.tr('plan.calcBest')}: ${best.name(bangla: bangla)}',
            key: const ValueKey<String>('plan-calc-best'),
            style: EcomsbdType.bodyStrong,
          ),
        for (var i = 1; i < list.length; i++)
          if (breakEven(list[i - 1], list[i]) case final int from)
            Text(
              context.tr('plan.breakEven', <String, Object?>{
                'name': list[i].name(bangla: bangla),
                'amount': context.taka(((from + 99) ~/ 100) * 100),
              }),
              style: EcomsbdType.caption,
            ),
      ],
    );
  }
}

/// What is left of SMS and calls, by source, about how many days, and Top up.
class CreditBars extends ConsumerWidget {
  const CreditBars({this.kinds = const <String>['SMS', 'CALLS'], super.key});

  final List<String> kinds;

  static const Map<String, Color> _colours = <String, Color>{
    'plan': EcomsbdColors.orange,
    'ad_bonus': EcomsbdColors.green,
    'grants': EcomsbdColors.amber,
    'bought': EcomsbdColors.blue,
  };

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final credits = ref.watch(creditsProvider).valueOrNull;
    if (credits == null) return const SizedBox.shrink();
    return Column(
      key: const ValueKey<String>('credit-bars'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        for (final row in credits.rows)
          if (kinds.contains(row.kind)) _bar(context, row, credits.lowPct),
      ],
    );
  }

  Widget _bar(BuildContext context, CreditBalance row, int lowPct) {
    final level = row.level(lowPct);
    final total = row.totalMonth ?? 0;
    return Padding(
      key: ValueKey<String>('credit-${row.kind}'),
      padding: const EdgeInsets.only(bottom: EcomsbdSpacing.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Row(
            children: <Widget>[
              Expanded(
                child: Text(
                  context.tr(row.sms ? 'fee.sms' : 'fee.calls'),
                  style: EcomsbdType.bodyStrong,
                ),
              ),
              Text(
                level == 'free'
                    ? context.tr('plan.notCounted')
                    : context.tr('plan.left', <String, Object?>{
                        'n': row.totalLeft ?? 0,
                      }),
                style: EcomsbdType.bodyStrong.copyWith(
                  color: switch (level) {
                    'empty' => Tone.bad.ink,
                    'low' => Tone.warning.ink,
                    _ => null,
                  },
                ),
              ),
            ],
          ),
          if (level != 'free') ...<Widget>[
            const SizedBox(height: EcomsbdSpacing.xs),
            ClipRRect(
              borderRadius: BorderRadius.circular(999),
              child: SizedBox(
                height: 6,
                child: Row(
                  children: <Widget>[
                    for (final bar in row.bars)
                      Expanded(
                        flex: bar.units,
                        child: ColoredBox(color: _colours[bar.source]!),
                      ),
                    if (total > (row.totalLeft ?? 0))
                      Expanded(
                        flex: total - (row.totalLeft ?? 0),
                        child: const ColoredBox(
                          color: EcomsbdColors.neutralSoft,
                        ),
                      ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: EcomsbdSpacing.xs),
            Text(
              <String>[
                for (final bar in row.bars)
                  '${context.tr('plan.source.${bar.source}')} ${bar.units}',
                if (row.daysLeft != null)
                  context.tr('plan.daysLeft', <String, Object?>{
                    'n': row.daysLeft,
                  }),
              ].join(' · '),
              style: EcomsbdType.caption,
            ),
            if (level == 'low' || level == 'empty') const TopUpButton(),
          ],
        ],
      ),
    );
  }
}

/// "Top up": the pack list on the Workstation page.
class TopUpButton extends StatelessWidget {
  const TopUpButton({super.key});

  @override
  Widget build(BuildContext context) => Align(
    alignment: AlignmentDirectional.centerStart,
    child: OutlinedButton(
      key: const ValueKey<String>('top-up'),
      onPressed: () => openTopUp(context),
      child: Text(context.tr('fee.open')),
    ),
  );
}

/// "From {date} the Free fee is 15 % — Growth keeps it at 7 %": only before that day.
class FeeChangeBanner extends ConsumerWidget {
  const FeeChangeBanner({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final pricing = ref.watch(publicPricingProvider).valueOrNull;
    if (pricing == null) return const SizedBox.shrink();
    final change = feeChange(pricing.next, pricing.freeFeeBps, DateTime.now());
    if (change == null) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: EcomsbdSpacing.xs),
      child: Text(
        context.tr('plan.banner', <String, Object?>{
          'date': formatDay(change.date.toLocal()),
          'free': percentOfBps(change.freeBps),
          'name': change.plan.name(bangla: isBangla(context)),
          'rate': percentOfBps(change.plan.feeBps),
        }),
        key: const ValueKey<String>('fee-change-banner'),
        style: EcomsbdType.caption.copyWith(color: Tone.warning.ink),
      ),
    );
  }
}

/// "On Growth this deal's fee would be ৳X (save ৳Y)": only when it saves.
class PlanSaveLine extends ConsumerWidget {
  const PlanSaveLine({required this.view, super.key});

  final FeeView view;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final bps = view.feeBps;
    final plans = ref.watch(publicPricingProvider).valueOrNull?.plans;
    if (bps == null || plans == null || plans.isEmpty) {
      return const SizedBox.shrink();
    }
    final current =
        plans.where((plan) => plan.feeBps == bps).firstOrNull?.code ?? 'free';
    final saving = planSaving(
      plans,
      current,
      view.creatorPaisa,
      paidPaisa: view.feePaisa,
    );
    if (saving == null) return const SizedBox.shrink();
    return Text(
      context.tr('plan.saveLine', <String, Object?>{
        'name': saving.plan.name(bangla: isBangla(context)),
        'fee': context.taka(saving.feePaisa),
        'save': context.taka(saving.savePaisa),
      }),
      key: const ValueKey<String>('fee-plan-save'),
      style: EcomsbdType.caption,
    );
  }
}
