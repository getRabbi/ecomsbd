import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/billing/models.dart' show Offer;
import '../../data/billing/billing_providers.dart';
import '../../data/billing/plans.dart';
import '../billing/fee_widgets.dart' show PhoneUnlock;
import '../billing/plans_card.dart';
import '../billing/workstation_screen.dart';
import '../hire/hire_page.dart' show errorText;
import '../market_v2/mv_ui.dart';
import 'seller_ui.dart';

/// Growth is `starter` in the API.
const Map<String, (String, String)> _names = <String, (String, String)>{
  'free': ('Free', 'ফ্রি'),
  'starter': ('Growth', 'গ্রোথ'),
  'pro': ('Pro', 'প্রো'),
};

String planName(BuildContext context, String code) {
  final name = _names[code];
  return name == null
      ? code
      : context.bangla
      ? name.$2
      : name.$1;
}

/// The slider goes to ৳70,000 in steps of ৳500, further for a shop that pays more.
const int _step = 50000;
const int _top = 7000000;

/// Plan and fee (`PhonePlans`, D19): the cheapest plan from what the shop pays creators.
/// Nobody is moved without their own tap.
class PlansPage extends ConsumerStatefulWidget {
  const PlansPage({super.key});

  @override
  ConsumerState<PlansPage> createState() => _PlansPageState();
}

class _PlansPageState extends ConsumerState<PlansPage> {
  int? _deals;
  bool _busy = false;
  Object? _error;

  Future<void> _reload() => ref.refresh(planOptionsProvider.future);

  Future<void> _trial() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref.read(billingRepositoryProvider).startTrial();
      if (!mounted) return;
      mvToast(context, context.mv('plan.trialStarted'));
      ref
        ..invalidate(planOptionsProvider)
        ..invalidate(creditsProvider);
    } on Object catch (error) {
      if (mounted) setState(() => _error = error);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _choose(Plan plan, PlanOptions options) => unawaited(
    openSeller<void>(context, _PayPlanPage(plan: plan, options: options)),
  );

  @override
  Widget build(BuildContext context) {
    final owner =
        ref.watch(authControllerProvider).profile?.can('billing.manage') ??
        false;
    final answer = owner ? ref.watch(planOptionsProvider) : null;
    final options = answer?.valueOrNull;
    return SellerPage(
      key: const ValueKey<String>('plans-page'),
      title: context.mv('s.plan.title'),
      onRefresh: owner ? _reload : null,
      foot: options == null ? null : _foot(context, options),
      children: <Widget>[
        const FeeChangeBanner(),
        if (!owner)
          SlCard(
            children: <Widget>[Text(context.mv('s.plan.owner'), style: slText)],
          )
        else if (options != null)
          ..._body(context, options)
        else if (answer!.hasError)
          MvError(answer.error!, onRetry: () => unawaited(_reload()))
        else
          const MvWait(height: 420),
        SlCard(
          onTap: () =>
              unawaited(openSeller<void>(context, const WorkstationScreen())),
          children: <Widget>[
            SlLine(
              key: const ValueKey<String>('plan-packs'),
              title: context.mv('s.plan.packs'),
              sub: context.mv('s.plan.offers'),
              action: const Icon(Icons.chevron_right_rounded, color: slSoft),
            ),
          ],
        ),
      ],
    );
  }

  List<Widget> _body(BuildContext context, PlanOptions options) {
    final real = options.dealValue30dPaisa;
    final start = real > 0 ? real : calcDefaultPaisa;
    final deals = _deals ?? start;
    final top = start > _top ? (start / _step).ceil() * _step : _top;
    final advice = planAdvice(options.plans, deals);
    final plans = choosable(options.plans);
    return <Widget>[
      SlNavy(
        key: const ValueKey<String>('plan-calc'),
        children: <Widget>[
          Text(
            context.mv('s.plan.how'),
            style: slHint.copyWith(color: slNavySoft),
          ),
          Text(
            context.taka(deals),
            style: slStrong.copyWith(fontSize: 30, color: Colors.white),
          ),
          Semantics(
            label: context.mv('s.plan.slide'),
            child: Slider(
              key: const ValueKey<String>('plan-slider'),
              value: deals.toDouble().clamp(0, top.toDouble()),
              max: top.toDouble(),
              divisions: top ~/ _step,
              activeColor: const Color(0xFFFF8A5C),
              inactiveColor: const Color(0xFF3A5276),
              semanticFormatterCallback: (value) => context.taka(value.round()),
              onChanged: (value) =>
                  setState(() => _deals = (value / _step).round() * _step),
            ),
          ),
          Text(
            context.mv(real > 0 ? 's.plan.yours' : 's.plan.example') +
                (real > 0 && deals != real ? ': ${context.taka(real)}' : ''),
            style: slHint.copyWith(color: slNavySoft),
          ),
          if (advice != null)
            Semantics(
              liveRegion: true,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    context.mv('s.plan.cheapest', <String, Object?>{
                      'plan': planName(context, advice.best.code),
                    }),
                    key: const ValueKey<String>('plan-advice'),
                    style: slStrong.copyWith(fontSize: 17, color: Colors.white),
                  ),
                  Text(
                    <String>[
                      if (advice.saves case (:final paisa, :final than))
                        context.mv('s.plan.save', <String, Object?>{
                          'plan': planName(context, than.code),
                          'sum': context.taka(paisa),
                        }),
                      if (advice.next case (:final plan, :final fromPaisa))
                        context.mv('s.plan.from', <String, Object?>{
                          'plan': planName(context, plan.code),
                          'sum': context.taka(fromPaisa),
                        })
                      else
                        context.mv('s.plan.most'),
                    ].join(' '),
                    style: slHint.copyWith(color: Colors.white),
                  ),
                ],
              ),
            ),
        ],
      ),
      for (final (i, plan) in plans.indexed)
        _PlanCard(
          plan: plan,
          below: i == 0 ? null : plans[i - 1],
          deals: deals,
          best: advice?.best.code == plan.code,
          options: options,
          onChoose: () => _choose(plan, options),
        ),
      if (options.current != 'free' && options.periodEnd != null)
        SlCard(children: <Widget>[CurrentPlan(options: options)]),
      if (options.trialReason == 'PHONE')
        if (_tried(options) case final Plan plan)
          SlCard(
            children: <Widget>[
              Text(context.mv('plan.trialPhone'), style: slText),
              PhoneUnlock(
                offer: Offer(
                  id: 'plan-trial',
                  nameEn: _tryName(context, plan, options),
                  nameBn: _tryName(context, plan, options),
                  ruleEn: '',
                  ruleBn: '',
                ),
                onDone: () => unawaited(_trial()),
              ),
            ],
          ),
      if (_error != null) SlNote(errorText(_error!), tone: SlNoteTone.bad),
      Text(context.mv('s.plan.vat'), style: slHint),
    ];
  }

  Plan? _tried(PlanOptions options) => options.trialDays <= 0
      ? null
      : options.plans
            .where(
              (plan) =>
                  plan.code == options.trialPlan &&
                  plan.code != options.current,
            )
            .firstOrNull;

  String _tryName(BuildContext context, Plan plan, PlanOptions options) =>
      context.mv('s.plan.try', <String, Object?>{
        'plan': planName(context, plan.code),
        'n': context.digits(options.trialDays),
      });

  /// The one next step: the free days once.
  Widget? _foot(BuildContext context, PlanOptions options) {
    final plan = _tried(options);
    if (plan == null || options.trialReason != null) return null;
    return SlButton.main(
      _tryName(context, plan, options),
      key: const ValueKey<String>('plan-trial'),
      big: true,
      busy: _busy,
      onPressed: options.trialAvailable ? () => unawaited(_trial()) : null,
    );
  }
}

class _PlanCard extends StatelessWidget {
  const _PlanCard({
    required this.plan,
    required this.below,
    required this.deals,
    required this.best,
    required this.options,
    required this.onChoose,
  });

  final Plan plan;
  final Plan? below;
  final int deals;
  final bool best;
  final PlanOptions options;
  final VoidCallback onChoose;

  @override
  Widget build(BuildContext context) {
    final name = planName(context, plan.code);
    final mine = options.current == plan.code;
    final total = plan.month(deals);
    final under = below;
    String n(int value) => context.digits(value);
    // Said on the plan itself: a line that does not run for this shop yet is not sold as
    // if it did.
    final soon = <String>[
      if (!options.callsOpen) context.mv('s.plan.soonCalls'),
      if (!options.aiOpen) context.mv('s.plan.soonAi'),
    ].join(', ');
    final perks = <String>[
      context.mv('s.plan.fee', <String, Object?>{
        'rate': context.percent(plan.feeBps),
      }),
      context.mv('s.plan.sms', <String, Object?>{
        'sms': n(plan.sms),
        'calls': n(plan.calls),
      }),
      context.mv('s.plan.ai', <String, Object?>{'count': n(plan.aiParse)}),
      if (under != null && !under.free)
        context.mv('s.plan.all', <String, Object?>{
          'plan': planName(context, under.code),
        }),
      if (plan.prioritySupport) context.mv('s.plan.priority'),
      if (plan.free) context.mv('s.plan.tools'),
    ];
    // Google Play renews its own plans; paying here as well would be paying twice.
    final elsewhere =
        mine && options.source != 'manual_admin' && !options.onTrial;
    return SlCard(
      key: ValueKey<String>('plan-${plan.code}'),
      strong: best,
      children: <Widget>[
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 10,
          children: <Widget>[
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(name, style: slTitle),
                  Text(
                    '${context.taka(plan.monthlyPaisa)} ${context.mv('s.plan.month')}',
                    style: slHint,
                  ),
                  Text(
                    plan.free
                        ? context.mv('s.plan.noCard')
                        : context.mv('s.plan.year', <String, Object?>{
                            'sum': context.taka(plan.yearlyPaisa),
                          }),
                    style: slHint,
                  ),
                ],
              ),
            ),
            Flexible(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: <Widget>[
                  Text(
                    context.taka(total),
                    style: slStrong.copyWith(fontSize: 19),
                  ),
                  Text(
                    context.mv('s.plan.would'),
                    textAlign: TextAlign.end,
                    style: slHint,
                  ),
                ],
              ),
            ),
          ],
        ),
        for (final perk in perks)
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 8,
            children: <Widget>[
              const DoneMark(done: true),
              Expanded(child: Text(perk, style: slText)),
            ],
          ),
        if (soon.isNotEmpty)
          Text(
            context.mv('s.plan.soon', <String, Object?>{'what': soon}),
            style: slHint,
          ),
        if (mine)
          Text(
            context.mv('s.plan.on', <String, Object?>{'plan': name}),
            key: const ValueKey<String>('plan-mine'),
            style: slStrong,
          ),
        if (plan.free) ...<Widget>[
          if (!mine) Text(context.mv('s.plan.toFree'), style: slHint),
        ] else if (options.payWith != 'TRX_ID') ...<Widget>[
          // PLAY or WEB_ONLY: words only, no link (Google Play policy).
          if (!mine) Text(context.mv('plan.webOnly'), style: slHint),
        ] else if (!elsewhere) ...<Widget>[
          if (options.available)
            SlButton(
              context.mv(
                mine
                    ? (options.onTrial ? 's.plan.keep' : 's.plan.renew')
                    : 's.plan.choose',
                <String, Object?>{'plan': name},
              ),
              key: ValueKey<String>('plan-pay-${plan.code}'),
              big: true,
              onPressed: onChoose,
            )
          else
            Text(context.mv('plan.payOff'), style: slHint),
        ],
      ],
    );
  }
}

/// Month or year, then bKash or Nagad with a TrxID.
class _PayPlanPage extends StatefulWidget {
  const _PayPlanPage({required this.plan, required this.options});

  final Plan plan;
  final PlanOptions options;

  @override
  State<_PayPlanPage> createState() => _PayPlanPageState();
}

class _PayPlanPageState extends State<_PayPlanPage> {
  bool _yearly = false;

  @override
  Widget build(BuildContext context) => SellerPage(
    title: context.mv('s.plan.choose', <String, Object?>{
      'plan': planName(context, widget.plan.code),
    }),
    children: <Widget>[
      SlCard(
        children: <Widget>[
          SlSegments(
            key: const ValueKey<String>('plan-period'),
            items: <(String, String)>[
              (
                'month',
                '${context.mv('plan.monthly')}, ${context.taka(widget.plan.monthlyPaisa)}',
              ),
              (
                'year',
                '${context.mv('plan.yearly')}, ${context.taka(widget.plan.yearlyPaisa)}',
              ),
            ],
            at: _yearly ? 'year' : 'month',
            onTap: (key) => setState(() => _yearly = key == 'year'),
          ),
          PlanPayForm(
            key: ValueKey<bool>(_yearly),
            plan: widget.plan,
            yearly: _yearly,
            options: widget.options,
          ),
        ],
      ),
    ],
  );
}
