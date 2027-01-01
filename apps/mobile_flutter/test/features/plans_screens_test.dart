import 'package:ecomsbd/core/api/api_error.dart';
import 'package:ecomsbd/data/billing/billing_providers.dart';
import 'package:ecomsbd/data/billing/plans.dart';
import 'package:ecomsbd/features/billing/fee_widgets.dart';
import 'package:ecomsbd/features/billing/plans_card.dart';
import 'package:ecomsbd/features/billing/workstation_screen.dart';
import 'package:ecomsbd/features/shared/data_state.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/fees_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'commerce_harness.dart';

const _phone = Size(360, 800);

/// The Pricing Book's plans (PLANS_PROMPT.md Part 1), at a given Free fee.
List<Map<String, dynamic>> _plans({
  int freeBps = 1000,
}) => <Map<String, dynamic>>[
  for (final (code, en, bn, month, year, bps, sms, calls, ai, trial)
      in <(String, String, String, int, int, int, int, int, int, int)>[
        ('free', 'Free', 'ফ্রি', 0, 0, freeBps, 50, 20, 1000, 0),
        ('starter', 'Growth', 'গ্রোথ', 49900, 499000, 700, 200, 50, 3000, 7),
        ('pro', 'Pro', 'প্রো', 149900, 1499000, 500, 600, 200, 10000, 0),
      ])
    <String, dynamic>{
      'code': code,
      'name_en': en,
      'name_bn': bn,
      'price_monthly_paisa': month,
      'price_yearly_paisa': year,
      'seller_fee_bps': bps,
      'sms_segments': sms,
      'auto_calls': calls,
      'ai_parse_monthly': ai,
      'ai_helpers_monthly': ai,
      'priority_support': code != 'free',
      'trial_days': trial,
      'on_sale': true,
    },
];

String _inDays(int days) =>
    DateTime.now().toUtc().add(Duration(days: days)).toIso8601String();

Map<String, dynamic> _config({int nextInDays = 9}) => <String, dynamic>{
  'pricing': <String, dynamic>{
    'seller_fee_bps': 1000,
    'benefits': <String, dynamic>{'sms_segments': 50, 'auto_calls': 20},
    'ad_bonus': <String, dynamic>{
      'sms_per_1000': 50,
      'calls_per_1000': 15,
      'sms_cap': 1000,
      'calls_cap': 300,
    },
    'plans': _plans(),
    'next': <String, dynamic>{
      'effective_from': _inDays(nextInDays),
      'seller_fee_bps': 1500,
      'plans': _plans(freeBps: 1500),
    },
  },
};

Map<String, dynamic> _options({
  String payWith = 'TRX_ID',
  String current = 'free',
  String? trialReason,
}) => <String, dynamic>{
  'plans': _plans(),
  'current': current == 'free'
      ? <String, dynamic>{'plan': 'free', 'status': 'none'}
      : <String, dynamic>{
          'plan': current,
          'status': 'ACTIVE',
          'source': 'manual',
          'trial': false,
          'period_end': _inDays(20),
          'grace_until': _inDays(23),
        },
  'trial': <String, dynamic>{
    'available': trialReason == null,
    'reason': trialReason,
    'plan': 'starter',
    'days': 7,
  },
  'pay_with': payWith,
  'available': true,
  'accounts': payWith == 'TRX_ID'
      ? <dynamic>[
          <String, dynamic>{
            'method': 'BKASH',
            'number': '01700000001',
            'label': 'Personal',
          },
        ]
      : <dynamic>[],
  'deal_value_30d_paisa': 2000000,
  'next': null,
};

const _credits = <String, dynamic>{
  'low_balance_pct': 20,
  'credits': <dynamic>[
    <String, dynamic>{
      'kind': 'SMS',
      'metered': true,
      'sources': <String, dynamic>{
        'plan': <String, dynamic>{'included': 200, 'used': 190, 'left': 10},
        'ad_bonus': 5,
        'grants': 0,
        'bought': 0,
      },
      'total_left': 15,
      'total_month': 205,
      'per_day': 5.0,
      'days_left': 3,
    },
    <String, dynamic>{
      'kind': 'CALLS',
      'metered': true,
      'sources': <String, dynamic>{
        'plan': <String, dynamic>{'included': 50, 'used': 10, 'left': 40},
        'ad_bonus': 0,
        'grants': 10,
        'bought': 0,
      },
      'total_left': 50,
      'total_month': 60,
      'per_day': 2.5,
      'days_left': 20,
    },
  ],
};

Map<String, dynamic> _quote({required int feePaisa}) => <String, dynamic>{
  'creator_paisa': 500000,
  'fee_gross_paisa': 50000,
  'discount_paisa': 50000 - feePaisa,
  'fee_paisa': feePaisa,
  'seller_total_paisa': 500000 + feePaisa,
  'seller_fee_bps': 1000,
  'promotion': null,
  'locked': null,
};

CommerceHarness _harness({
  Map<String, dynamic>? options,
  Map<String, dynamic>? config,
  int feePaisa = 50000,
}) =>
    CommerceHarness(
        extraOverrides: <Override>[
          canManageBillingProvider.overrideWithValue(true),
        ],
      )
      ..adapter.onJson('GET', '/billing/plan-options', options ?? _options())
      ..adapter.onJson('GET', '/billing/credits', _credits)
      ..adapter.onJson('GET', '/public/site-config', config ?? _config())
      ..adapter.onJson('GET', '/promotions/quote', _quote(feePaisa: feePaisa))
      ..adapter.onJson('GET', '/promotions/mine', <String, dynamic>{
        'items': <dynamic>[],
        'used': <dynamic>[],
        'held': <dynamic>[],
        'saved_paisa': 0,
        'phone': <String, dynamic>{'verified': true, 'last2': '77'},
      })
      ..adapter.onJson('GET', '/billing/packs', <String, dynamic>{
        'available': true,
        'pay_with': 'TRX_ID',
        'accounts': <dynamic>[],
        'packs': <dynamic>[],
        'credit': <dynamic>[],
      })
      ..adapter.onJson('GET', '/billing/manual-payments', <dynamic>[])
      ..adapter.onJson('POST', '/billing/plans/trial', <String, dynamic>{
        'plan': 'starter',
        'status': 'TRIAL',
      })
      ..adapter.onJson('POST', '/billing/plans/pay', <String, dynamic>{
        'id': 'mp-1',
        'status': 'PENDING',
      });

Widget _in(AppLocale locale, Widget child) {
  activeAppLocale = locale;
  return Builder(
    builder: (context) => Localizations.override(
      context: context,
      locale: Locale(locale.name),
      child: child,
    ),
  );
}

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pump();
  await tester.tap(finder);
  await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
}

String _fill(String text, Map<String, String> vars) => vars.entries.fold(
  text,
  (out, row) => out.replaceAll('{${row.key}}', row.value),
);

void main() {
  tearDown(() => activeAppLocale = AppLocale.en);

  final later = Plan.list(_plans(freeBps: 1500));

  test('both languages have every plan string', () {
    expect(feesBn.keys.toSet(), feesEn.keys.toSet());
    expect(feesEn.keys.where((key) => key.startsWith('plan.')), isNotEmpty);
  });

  test('the calculator picks Free, Growth and Pro at ৳5k, ৳20k and ৳60k', () {
    expect(bestPlan(later, 500000)?.code, 'free');
    expect(bestPlan(later, 2000000)?.code, 'starter');
    expect(bestPlan(later, 6000000)?.code, 'pro');
    // Break-evens of the Pricing Book: ৳6,238 and ৳50,000.
    expect(breakEven(later[0], later[1]), 623750);
    expect(breakEven(later[1], later[2]), 5000000);
  });

  test('the save line is offered only when it saves', () {
    final saving = planSaving(later, 'free', 500000);
    expect(saving?.plan.code, 'starter');
    expect(saving?.feePaisa, 35000);
    expect(saving?.savePaisa, 40000);
    expect(planSaving(later, 'free', 500000, paidPaisa: 0), isNull);
    expect(planSaving(later, 'pro', 500000), isNull);
    expect(planSaving(later, 'free', 0), isNull);
  });

  test('the banner shows only before the date, and only when Free goes up', () {
    final now = DateTime.utc(2026, 12, 22);
    final next = PlanNext(
      effectiveFrom: DateTime.utc(2027, 1, 1),
      feeBps: 1500,
      plans: later,
    );
    final change = feeChange(next, 1000, now);
    expect(change?.freeBps, 1500);
    expect(change?.plan.code, 'starter');
    expect(feeChange(next, 1000, DateTime.utc(2027, 1, 2)), isNull);
    expect(feeChange(next, 1500, now), isNull);
    expect(feeChange(null, 1000, now), isNull);
  });

  test('a plan promises calls and AI reading only where they run', () {
    final open = PlanOptions.fromJson(_options());
    // An older API says nothing about them: that is not a no.
    expect(<bool>[open.callsOpen, open.aiOpen], <bool>[true, true]);
    final shut = PlanOptions.fromJson(<String, dynamic>{
      ..._options(),
      'features': const <String, dynamic>{
        'auto_calls': false,
        'ai_parse': true,
      },
    });
    expect(<bool>[shut.callsOpen, shut.aiOpen], <bool>[false, true]);
  });

  testWidgets('a line that does not run yet says Soon, and why', (
    tester,
  ) async {
    for (final (locale, strings) in <(AppLocale, Map<String, String>)>[
      (AppLocale.en, feesEn),
      (AppLocale.bn, feesBn),
    ]) {
      await pumpCommerceScreen(
        tester,
        _in(locale, const SingleChildScrollView(child: PlansCard())),
        harness: _harness(
          options: <String, dynamic>{
            ..._options(),
            'features': <String, dynamic>{
              'auto_calls': false,
              'ai_parse': true,
            },
          },
        ),
        size: _phone,
      );
      expect(find.textContaining(strings['plan.callsSoon']!), findsNWidgets(3));
      expect(find.textContaining(strings['plan.aiSoon']!), findsNothing);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets('a grey Choose says why, in both languages', (tester) async {
    for (final (locale, strings) in <(AppLocale, Map<String, String>)>[
      (AppLocale.en, feesEn),
      (AppLocale.bn, feesBn),
    ]) {
      await pumpCommerceScreen(
        tester,
        _in(locale, const SingleChildScrollView(child: PlansCard())),
        harness: _harness(
          options: <String, dynamic>{..._options(), 'available': false},
        ),
        size: _phone,
      );
      expect(find.text(strings['plan.payOff']!), findsNWidgets(2));
      await tester.pumpWidget(const SizedBox());
    }
  });

  test('credit bars follow the meter order and warn when low', () {
    final credits = Credits.fromJson(_credits);
    final sms = credits.rows.first;
    expect(sms.bars.map((bar) => bar.source), <String>['plan', 'ad_bonus']);
    expect(sms.level(credits.lowPct), 'low');
    expect(credits.rows.last.level(credits.lowPct), 'ok');
    expect(
      CreditBalance.fromJson(const <String, dynamic>{
        'kind': 'CALLS',
        'metered': true,
        'total_left': 0,
        'total_month': 0,
      }).level(20),
      'empty',
    );
    expect(
      CreditBalance.fromJson(const <String, dynamic>{'kind': 'SMS'}).level(20),
      'free',
    );
  });

  for (final locale in AppLocale.values) {
    final bangla = locale == AppLocale.bn;
    final t = bangla ? feesBn : feesEn;
    final growth = bangla ? 'গ্রোথ' : 'Growth';

    testWidgets('Workstation sells plans and shows credit in ${locale.name}', (
      tester,
    ) async {
      await pumpCommerceScreen(
        tester,
        _in(locale, const WorkstationScreen()),
        harness: _harness(),
        size: _phone,
      );
      expect(
        find.byKey(const ValueKey<String>('fee-change-banner')),
        findsOneWidget,
      );
      await scrollTo(tester, find.byKey(const ValueKey<String>('plan-pro')));
      for (final code in <String>['free', 'starter', 'pro']) {
        expect(find.byKey(ValueKey<String>('plan-$code')), findsOneWidget);
      }
      expect(find.text(t['plan.mine']!), findsOneWidget);
      expectNoOverflow(tester);

      await _tap(
        tester,
        find.byKey(const ValueKey<String>('plan-period-true')),
      );
      expect(
        find.text(
          _fill(t['plan.perYear']!, <String, String>{
            'price': locale == AppLocale.bn ? '৳৪,৯৯০' : '৳4,990',
          }),
        ),
        findsOneWidget,
      );

      await scrollTo(
        tester,
        find.byKey(const ValueKey<String>('plan-calc-best')),
      );
      expect(find.text('${t['plan.calcBest']}: $growth'), findsOneWidget);
      await tester.enterText(
        find.byKey(const ValueKey<String>('plan-calc-input')),
        '60000',
      );
      await tester.pump();
      expect(
        find.text('${t['plan.calcBest']}: ${bangla ? 'প্রো' : 'Pro'}'),
        findsOneWidget,
      );

      await scrollTo(tester, find.byKey(const ValueKey<String>('credit-SMS')));
      expect(
        find.textContaining(
          _fill(t['plan.daysLeft']!, <String, String>{'n': '3'}),
        ),
        findsOneWidget,
      );
      expect(find.byKey(const ValueKey<String>('top-up')), findsOneWidget);
      expectNoOverflow(tester);
    });
  }

  testWidgets('the trial starts with one tap once the phone is proved', (
    tester,
  ) async {
    final harness = await pumpCommerceScreen(
      tester,
      const SingleChildScrollView(child: PlansCard()),
      harness: _harness(),
      size: _phone,
    );
    await _tap(tester, find.byKey(const ValueKey<String>('plan-trial')));
    expect(harness.adapter.to('POST', '/billing/plans/trial'), hasLength(1));
    expect(find.byKey(const ValueKey<String>('plan-note')), findsOneWidget);
  });

  testWidgets('a used trial is not offered again', (tester) async {
    await pumpCommerceScreen(
      tester,
      const SingleChildScrollView(child: PlansCard()),
      harness: _harness(options: _options(trialReason: 'USED')),
      size: _phone,
    );
    expect(find.byKey(const ValueKey<String>('plan-trial')), findsNothing);
    expect(find.text(feesEn['plan.trialUsed']!), findsOneWidget);
  });

  testWidgets('a TrxID pays for Growth on a direct build', (tester) async {
    final harness = await pumpCommerceScreen(
      tester,
      const SingleChildScrollView(child: PlansCard()),
      harness: _harness(),
      size: _phone,
    );
    await _tap(
      tester,
      find.byKey(const ValueKey<String>('plan-choose-starter')),
    );
    await tester.enterText(
      find.byKey(const ValueKey<String>('plan.payer')),
      '01712345678',
    );
    await tester.enterText(
      find.byKey(const ValueKey<String>('plan.trx')),
      'abc123xyz',
    );
    await _tap(tester, find.byKey(const ValueKey<String>('plan.submit')));
    expect(
      harness.adapter.to('POST', '/billing/plans/pay').single.jsonBody,
      <String, dynamic>{
        'plan_code': 'starter',
        'period': 'MONTHLY',
        'method': 'BKASH',
        'payer_number': '01712345678',
        'trx_id': 'ABC123XYZ',
      },
    );
    expect(find.byKey(const ValueKey<String>('plan-paid')), findsOneWidget);
    expectNoOverflow(tester);
  });

  testWidgets('the Play build says "Subscribe on web" and links nowhere', (
    tester,
  ) async {
    await pumpCommerceScreen(
      tester,
      const SingleChildScrollView(child: PlansCard()),
      harness: _harness(options: _options(payWith: 'WEB_ONLY')),
      size: _phone,
    );
    expect(
      find.byKey(const ValueKey<String>('plan-web-only-starter')),
      findsOneWidget,
    );
    expect(
      find.byKey(const ValueKey<String>('plan-choose-starter')),
      findsNothing,
    );
    expect(find.textContaining('http'), findsNothing);
    expect(find.byKey(const ValueKey<String>('plan-pay-form')), findsNothing);
  });

  testWidgets('a paid plan shows its end and that it does not renew', (
    tester,
  ) async {
    await pumpCommerceScreen(
      tester,
      const SingleChildScrollView(child: PlansCard()),
      harness: _harness(
        options: _options(current: 'starter', trialReason: 'ON_PLAN'),
      ),
      size: _phone,
    );
    expect(find.byKey(const ValueKey<String>('plan-current')), findsOneWidget);
    expect(find.byKey(const ValueKey<String>('plan-trial')), findsNothing);
  });

  testWidgets('the deal fee names what Growth would save, only when it saves', (
    tester,
  ) async {
    await pumpCommerceScreen(
      tester,
      const SingleChildScrollView(
        child: DealFee(type: 'COMMISSION', amountPaisa: 500000),
      ),
      harness: _harness(),
      size: _phone,
    );
    expect(
      find.text(
        _fill(feesEn['plan.saveLine']!, <String, String>{
          'name': 'Growth',
          'fee': '৳350',
          'save': '৳150',
        }),
      ),
      findsOneWidget,
    );
    expect(
      find.byKey(const ValueKey<String>('fee-change-banner')),
      findsOneWidget,
    );
  });

  testWidgets('no save line when an offer already makes the fee 0', (
    tester,
  ) async {
    await pumpCommerceScreen(
      tester,
      const SingleChildScrollView(
        child: DealFee(type: 'COMMISSION', amountPaisa: 500000),
      ),
      harness: _harness(feePaisa: 0, config: _config(nextInDays: -1)),
      size: _phone,
    );
    expect(find.byKey(const ValueKey<String>('fee-plan-save')), findsNothing);
    expect(
      find.byKey(const ValueKey<String>('fee-change-banner')),
      findsNothing,
    );
  });

  testWidgets('a limit error opens Workstation on the packs', (tester) async {
    await pumpCommerceScreen(
      tester,
      const ErrorStateCard(
        error: ApiError(
          code: ApiErrorCode.entitlementRequired,
          messageBn: 'এসএমএস শেষ।',
          messageEn: 'No SMS left this month.',
          retryable: false,
          statusCode: 402,
          details: <String, dynamic>{'entitlement': 'sms_segments_monthly'},
        ),
      ),
      harness: _harness(),
      size: _phone,
    );
    await _tap(tester, find.text(feesEn['fee.open']!));
    expect(
      find.byWidgetPredicate(
        (widget) => widget is WorkstationScreen && widget.topUp,
      ),
      findsOneWidget,
    );
  });

  testWidgets('a low balance offers Top up', (tester) async {
    await pumpCommerceScreen(
      tester,
      const SingleChildScrollView(child: CreditBars()),
      harness: _harness(),
      size: _phone,
    );
    expect(find.byKey(const ValueKey<String>('credit-SMS')), findsOneWidget);
    expect(find.byKey(const ValueKey<String>('credit-CALLS')), findsOneWidget);
    // SMS is low (15 of 205), calls are not: one button.
    expect(find.byKey(const ValueKey<String>('top-up')), findsOneWidget);
    await _tap(tester, find.byKey(const ValueKey<String>('top-up')));
    expect(
      find.byWidgetPredicate(
        (widget) => widget is WorkstationScreen && widget.topUp,
      ),
      findsOneWidget,
    );
  });
}
