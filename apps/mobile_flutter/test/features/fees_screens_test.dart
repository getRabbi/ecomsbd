import 'dart:async';
import 'dart:io';

import 'package:ecomsbd/app/router.dart';
import 'package:ecomsbd/core/api/api_error.dart';
import 'package:ecomsbd/data/auth/auth_controller.dart';
import 'package:ecomsbd/data/billing/billing_providers.dart';
import 'package:ecomsbd/data/billing/manual_payment.dart';
import 'package:ecomsbd/data/billing/models.dart';
import 'package:ecomsbd/data/billing/pack_store.dart';
import 'package:ecomsbd/design/components/fee_breakdown.dart';
import 'package:ecomsbd/features/billing/fee_widgets.dart';
import 'package:ecomsbd/features/billing/workstation_screen.dart';
import 'package:ecomsbd/features/shared/data_state.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings_data.dart';
import 'package:ecomsbd/l10n/fees_strings.dart';
import 'package:ecomsbd/l10n/manual_payment_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'commerce_harness.dart';

const _phone = Size(360, 800);

const _offer = <String, dynamic>{
  'id': 'promo-1',
  'type': 'WELCOME_DEAL',
  'name_en': 'First deal, no fee',
  'name_bn': 'প্রথম ডিলে ফি নেই',
  'rule_en': 'Your first deal has no ecomsbd fee.',
  'rule_bn': 'আপনার প্রথম ডিলে ecomsbd ফি নেই।',
  'ends_at': '2027-01-31T06:00:00Z',
};

Map<String, dynamic> _quote({bool locked = false}) => <String, dynamic>{
  'creator_paisa': 500000,
  'fee_gross_paisa': 50000,
  'discount_paisa': locked ? 0 : 50000,
  'fee_paisa': locked ? 50000 : 0,
  'seller_total_paisa': locked ? 550000 : 500000,
  'seller_fee_bps': 1000,
  'promotion': locked ? null : <String, dynamic>{..._offer, 'up_to_paisa': 1},
  'locked': locked ? _offer : null,
};

Map<String, dynamic> _mine({
  bool needsPhone = false,
  List<String> held = const <String>[],
}) => <String, dynamic>{
  'items': <dynamic>[
    <String, dynamic>{
      ..._offer,
      'from': null,
      'use_at': 'DEAL',
      'needs_phone': needsPhone,
      'uses_left': 1,
      'cap_paisa': 100000,
      'left_paisa': 100000,
    },
  ],
  'used': <dynamic>[
    <String, dynamic>{..._offer, 'id': 'promo-used'},
  ],
  'held': held,
  'saved_paisa': 25000,
  'phone': <String, dynamic>{'verified': !needsPhone, 'last2': '77'},
};

Map<String, dynamic> _shelf({bool metered = true, bool play = false}) =>
    <String, dynamic>{
      'available': metered,
      'unavailable_reason': metered ? null : 'FREE_NOW',
      'pay_with': play ? 'PLAY' : 'TRX_ID',
      'accounts': metered && !play
          ? <dynamic>[
              <String, dynamic>{
                'method': 'BKASH',
                'number': '01700000001',
                'label': 'Personal',
              },
            ]
          : <dynamic>[],
      'packs': metered
          ? <dynamic>[
              for (final (code, sms, units) in const <(String, bool, int)>[
                ('sms_200', true, 200),
                ('calls_100', false, 100),
              ])
                <String, dynamic>{
                  'code': code,
                  'kind': sms ? 'SMS' : 'CALLS',
                  'name_en': '$units ${sms ? 'SMS' : 'calls'}',
                  'name_bn': '$units ${sms ? 'এসএমএস' : 'কল'}',
                  'units': units,
                  'price': <String, dynamic>{
                    'amount_paisa': 10000,
                    'currency': 'BDT',
                  },
                  'play_product_id': code,
                  'discount_paisa': sms ? 2000 : 0,
                },
            ]
          : <dynamic>[],
      'credit': <dynamic>[
        <String, dynamic>{
          'kind': 'SMS',
          'metered': metered,
          'included': metered ? 100 : null,
          'used': 80,
          'remaining': metered ? 20 : null,
          'extra_remaining': 0,
          'packs': <dynamic>[],
        },
        <String, dynamic>{
          'kind': 'CALLS',
          'metered': metered,
          'included': metered ? 30 : null,
          'used': 30,
          'remaining': metered ? 0 : null,
          'extra_remaining': metered ? 12 : 0,
          'packs': metered
              ? <dynamic>[
                  <String, dynamic>{
                    'source': 'AD_BONUS',
                    'units': 15,
                    'remaining': 12,
                    'expires_at': '2027-01-31T06:00:00Z',
                  },
                ]
              : <dynamic>[],
        },
      ],
    };

const _config = <String, dynamic>{
  'pricing': <String, dynamic>{
    'seller_fee_bps': 1000,
    'benefits': <String, dynamic>{'sms_segments': 100, 'auto_calls': 30},
    'ad_bonus': <String, dynamic>{
      'sms_per_1000': 50,
      'calls_per_1000': 15,
      'sms_cap': 1000,
      'calls_cap': 300,
    },
  },
};

class _FakeStore implements PackStore {
  final StreamController<PlayPurchase> out =
      StreamController<PlayPurchase>.broadcast();
  final List<String> bought = <String>[];
  int resent = 0;

  @override
  Stream<PlayPurchase> get purchases => out.stream;

  @override
  Future<bool> buy(String productId) async {
    bought.add(productId);
    return true;
  }

  @override
  Future<void> resend() async => resent++;
}

CommerceHarness _harness({
  bool owner = true,
  Map<String, dynamic>? shelf,
  Map<String, dynamic>? mine,
  PackStore? store,
}) =>
    CommerceHarness(
        extraOverrides: <Override>[
          canManageBillingProvider.overrideWithValue(owner),
          if (store != null) packStoreProvider.overrideWithValue(store),
        ],
      )
      ..adapter.onJson('GET', '/promotions/mine', mine ?? _mine())
      ..adapter.onJson('GET', '/promotions/quote', _quote())
      ..adapter.onJson('GET', '/public/site-config', _config)
      ..adapter.onJson('GET', '/billing/packs', shelf ?? _shelf())
      ..adapter.onJson('GET', '/billing/manual-payments', <dynamic>[]);

/// A Bangla tree, as `activeAppLocale` and the catalogue see it.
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

String? _textOf(WidgetTester tester, String key) =>
    tester.widget<Text>(find.byKey(ValueKey<String>(key))).data;

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pump();
  await tester.tap(finder);
  await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
}

void main() {
  tearDown(() => activeAppLocale = AppLocale.en);

  test('both languages have every fee string', () {
    expect(feesBn.keys.toSet(), feesEn.keys.toSet());
    expect(manualPaymentBn.keys.toSet(), manualPaymentEn.keys.toSet());
    expect(feesBn.values.where((v) => v.trim().isEmpty), isEmpty);
  });

  test('no copy sells a plan any more', () {
    final plan = RegExp(
      r'\bStarter\b|[Uu]pgrade|[Yy]our plan\b|[Ss]ee plans|Pro plan|আপগ্রেড|আপনার প্ল্যান',
    );
    for (final strings in <Map<String, String>>[
      englishStrings,
      banglaStrings,
    ]) {
      expect(<String, String>{
        for (final row in strings.entries)
          if (plan.hasMatch(row.value)) row.key: row.value,
      }, isEmpty);
    }
    final screens = Directory('lib/features').listSync(recursive: true);
    for (final file in screens.whereType<File>()) {
      expect(
        file.readAsStringSync().contains(RegExp('PlansScreen|PlanLocked')),
        isFalse,
        reason: file.path,
      );
    }
  });

  test('old plan links keep the sign-in and reach the Workstation page', () {
    expect(Routes.workstation, contains('/plans'));
    for (final path in Routes.workstation) {
      expect(
        authRedirect(const AuthState(stage: AuthStage.ready), path),
        isNull,
      );
      expect(
        authRedirect(const AuthState(stage: AuthStage.signedOut), path),
        Routes.login,
      );
    }
  });

  test('a made deal shows the fee before its discount', () {
    const view = FeeView.made(
      creatorPaisa: 500000,
      feePaisa: 30000,
      discountPaisa: 20000,
    );
    expect(view.grossPaisa, 50000);
    expect(view.totalPaisa, 530000);
    expect(percentOfBps(1000), '10%');
    expect(percentOfBps(1250), '12.5%');
  });

  test('an online payment is named as one, an unknown way neutrally', () {
    expect(manualPaymentEn[manualPaymentMethodKey('BKASH')], 'bKash');
    expect(manualPaymentEn[manualPaymentMethodKey('NAGAD')], 'Nagad');
    expect(
      manualPaymentEn[manualPaymentMethodKey('EPS')],
      'Online payment (EPS)',
    );
    expect(
      manualPaymentBn[manualPaymentMethodKey('EPS')],
      'অনলাইন পেমেন্ট (EPS)',
    );
    expect(manualPaymentMethodKey('ROCKET'), 'mp.other');
    expect(manualPaymentBn.keys.toSet(), manualPaymentEn.keys.toSet());
    final row = ManualPaymentSubmission.fromJson(<String, dynamic>{
      'id': 'p1',
      'amount': <String, dynamic>{'amount_paisa': 9900, 'currency': 'BDT'},
      'method': 'EPS',
      'trx_id': '12345678901234567890',
      'state': 'APPROVED',
      'refunded_at': '2027-01-05T00:00:00Z',
    });
    expect(row.refundedAt, isNotNull);
  });

  test('the phone app has no way to pay on the EPS page', () {
    for (final file in Directory(
      'lib',
    ).listSync(recursive: true).whereType<File>()) {
      if (!file.path.endsWith('.dart')) continue;
      final text = file.readAsStringSync();
      expect(
        text.contains('/billing/online') || text.contains("'EPS_"),
        isFalse,
        reason: file.path,
      );
    }
  });

  test('the TrxID and payer number are checked the way the server checks', () {
    expect(cleanTrxId('৮N৭A৬D৫C৪B'), '8N7A6D5C4B');
    expect(isTrxId('12345'), isFalse);
    expect(isBdMobile('০১৭০০০০০০৭৭'), isTrue);
    expect(isBdMobile('0123456789'), isFalse);
    expect(
      manualPaymentRefusalKey(<String, dynamic>{'code': 'TRX_ID_ALREADY_USED'}),
      'mp.errUsed',
    );
  });

  for (final locale in <AppLocale>[AppLocale.en, AppLocale.bn]) {
    final bangla = locale == AppLocale.bn;
    final t = bangla ? feesBn : feesEn;

    testWidgets('the breakdown lists every line in ${locale.name}', (
      tester,
    ) async {
      await pumpCommerceScreen(
        tester,
        _in(
          locale,
          SingleChildScrollView(
            child: FeeBreakdown(
              view: DealQuote.fromJson(_quote()).view,
              held: true,
            ),
          ),
        ),
        harness: _harness(),
        size: _phone,
      );
      expect(_textOf(tester, 'fee-creator'), '৳5,000');
      expect(_textOf(tester, 'fee-fee'), '৳500');
      expect(_textOf(tester, 'fee-offer'), '-৳500');
      expect(_textOf(tester, 'fee-total'), '৳5,000');
      expect(
        find.text(bangla ? 'প্রথম ডিলে ফি নেই' : 'First deal, no fee'),
        findsOneWidget,
      );
      expect(find.text(t['fee.review']!), findsOneWidget);
      expect(find.text(t['fee.creatorsFree']!), findsOneWidget);
      expectNoOverflow(tester);
    });

    testWidgets('a withdrawal fee changes the words in ${locale.name}', (
      tester,
    ) async {
      final harness = _harness()
        ..adapter.onJson('GET', '/public/site-config', <String, dynamic>{
          ..._config,
          'pricing': <String, dynamic>{
            ..._config['pricing'] as Map<String, dynamic>,
            'payout_fee_bps': 250,
          },
        });
      await pumpCommerceScreen(
        tester,
        _in(
          locale,
          SingleChildScrollView(
            child: FeeBreakdown(view: DealQuote.fromJson(_quote()).view),
          ),
        ),
        harness: harness,
        size: _phone,
      );
      expect(find.text(t['fee.creatorsFree']!), findsNothing);
      expect(
        find.text(
          t['fee.creatorsFreePayout']!.replaceAll(
            '{payout}',
            bangla ? '২.৫%' : '2.5%',
          ),
        ),
        findsOneWidget,
      );
      expectNoOverflow(tester);
    });

    testWidgets('Workstation shows what is left and sells in ${locale.name}', (
      tester,
    ) async {
      await pumpCommerceScreen(
        tester,
        _in(locale, const WorkstationScreen()),
        harness: _harness(),
        size: _phone,
      );
      expect(find.text(t['fee.title']!), findsOneWidget);
      await scrollTo(tester, find.byKey(const ValueKey<String>('credit')));
      expect(
        find.text(
          t['fee.leftOf']!
              .replaceAll('{left}', '20')
              .replaceAll('{all}', '100'),
        ),
        findsOneWidget,
      );
      expectNoOverflow(tester);
      await scrollTo(tester, find.byKey(const ValueKey<String>('mp.submit')));
      expect(
        find.text(
          t['fee.sendTo']!.replaceAll(
            '{amount}',
            locale == AppLocale.bn ? '৳৮০' : '৳80',
          ),
        ),
        findsOneWidget,
      );
      expect(find.text('01700000001 · Personal'), findsOneWidget);
      expectNoOverflow(tester);
    });

    testWidgets('the offer banner opens Workstation in ${locale.name}', (
      tester,
    ) async {
      await pumpCommerceScreen(
        tester,
        _in(locale, const OfferBanner()),
        harness: _harness(),
        size: _phone,
      );
      expect(
        find.text(bangla ? 'প্রথম ডিলে ফি নেই' : 'First deal, no fee'),
        findsOneWidget,
      );
      expectNoOverflow(tester);
      await _tap(tester, find.byKey(const ValueKey<String>('offer-banner')));
      expect(find.byType(WorkstationScreen), findsOneWidget);
    });
  }

  testWidgets('free now: nothing to buy, and the free numbers are named', (
    tester,
  ) async {
    await pumpCommerceScreen(
      tester,
      const WorkstationScreen(),
      harness: _harness(shelf: _shelf(metered: false)),
      size: _phone,
    );
    await scrollTo(tester, find.text(feesEn['fee.freeNow']!));
    expect(find.textContaining('100 free SMS and 30 free calls'), findsOne);
    expect(find.byKey(const ValueKey<String>('packs')), findsNothing);
  });

  testWidgets('still free, with a day set: the packs can be bought ahead', (
    tester,
  ) async {
    await pumpCommerceScreen(
      tester,
      const WorkstationScreen(topUp: true),
      harness: _harness(
        shelf: <String, dynamic>{
          ..._shelf(),
          'free_until': '2026-12-31T18:00:00Z',
        },
      ),
      size: _phone,
    );
    final ahead = find.byKey(const ValueKey<String>('packs-ahead'));
    await scrollTo(tester, ahead);
    expect(ahead, findsOneWidget);
    expect(find.textContaining('you can buy ahead'), findsOneWidget);
    expect(find.byKey(const ValueKey<String>('packs')), findsOneWidget);
  });

  for (final play in <bool>[false, true]) {
    testWidgets(
      'calls that cannot run are explained, never sold (play: $play)',
      (tester) async {
        final shelf = _shelf(play: play);
        final packs = (shelf['packs'] as List<dynamic>)
            .cast<Map<String, dynamic>>();
        await pumpCommerceScreen(
          tester,
          const WorkstationScreen(topUp: true),
          harness: _harness(
            shelf: <String, dynamic>{
              ...shelf,
              'packs': <dynamic>[packs.first],
              'not_usable': <dynamic>[
                <String, dynamic>{
                  ...packs.last,
                  'unavailable_reason': 'CALLS_NOT_AVAILABLE',
                },
              ],
            },
          ),
          size: _phone,
        );
        final why = find.byKey(const ValueKey<String>('packs-fee.noCalls'));
        await scrollTo(tester, why);
        expect(find.text(feesEn['fee.noCalls']!), findsOneWidget);
        expect(
          find.byKey(ValueKey<String>(play ? 'buy-sms_200' : 'pack-sms_200')),
          findsOneWidget,
        );
        expect(
          find.byKey(
            ValueKey<String>(play ? 'buy-calls_100' : 'pack-calls_100'),
          ),
          findsNothing,
        );
        expectNoOverflow(tester);
      },
    );
  }

  testWidgets('a member who cannot manage billing is told who can', (
    tester,
  ) async {
    final harness = await pumpCommerceScreen(
      tester,
      const WorkstationScreen(),
      harness: _harness(owner: false),
      size: _phone,
    );
    await scrollTo(tester, find.text(feesEn['fee.ownerOnly']!));
    expect(find.byKey(const ValueKey<String>('code-open')), findsNothing);
    expect(harness.adapter.to('GET', '/billing/packs'), isEmpty);
  });

  testWidgets('a code is checked, then used, in the server words', (
    tester,
  ) async {
    var used = 0;
    final harness = _harness();
    Map<String, dynamic> answer(String code, String path) => <String, dynamic>{
      'valid': code == 'EID2027',
      'result': code == 'EID2027'
          ? (path == 'apply' ? 'SAVED' : 'VALID')
          : 'EXPIRED',
      'message_en': code == 'EID2027'
          ? 'This code works.'
          : 'This code has ended.',
      'message_bn': 'x',
    };
    for (final path in const <String>['check', 'apply']) {
      harness.adapter.on('POST', '/promotions/code/$path', (request) {
        return FakeReply(answer(request.jsonBody['code'] as String, path));
      });
    }
    await pumpCommerceScreen(
      tester,
      CodeField(
        codeContext: const <String, dynamic>{'place': 'DEAL'},
        onUsed: () => used++,
      ),
      harness: harness,
      size: _phone,
    );
    final input = find.byKey(const ValueKey<String>('code-input'));
    final check = find.byKey(const ValueKey<String>('code-check'));
    await _tap(tester, find.byKey(const ValueKey<String>('code-open')));
    await tester.enterText(input, 'OLD');
    await tester.pump();
    await _tap(tester, check);
    expect(_textOf(tester, 'code-answer'), 'This code has ended.');
    expect(find.byKey(const ValueKey<String>('code-use')), findsNothing);

    await tester.enterText(input, 'EID2027');
    await tester.pump();
    expect(find.byKey(const ValueKey<String>('code-answer')), findsNothing);
    await _tap(tester, check);
    expect(_textOf(tester, 'code-answer'), 'This code works.');
    expect(harness.adapter.to('POST', '/promotions/code/apply'), isEmpty);
    await _tap(tester, find.byKey(const ValueKey<String>('code-use')));
    expect(_textOf(tester, 'code-answer'), contains(feesEn['fee.saved']!));
    expect(used, 1);
    expect(
      harness.adapter
          .to('POST', '/promotions/code/apply')
          .single
          .jsonBody['context'],
      <String, dynamic>{'place': 'DEAL'},
    );
    expectNoOverflow(tester);
  });

  testWidgets('a deal offers the phone check, and asks again after it', (
    tester,
  ) async {
    var proved = false;
    final harness = _harness(mine: _mine(needsPhone: true));
    harness.adapter
      ..on(
        'GET',
        '/promotions/quote',
        (_) => FakeReply(_quote(locked: !proved)),
      )
      ..onJson('POST', '/promotions/phone/start', <String, dynamic>{
        'challenge_id': 'ch-1',
      })
      ..on('POST', '/promotions/phone/verify', (_) {
        proved = true;
        return const FakeReply(<String, dynamic>{'verified': true});
      });
    await pumpCommerceScreen(
      tester,
      const SingleChildScrollView(
        child: DealFee(type: 'SPONSOR', amountPaisa: 500000),
      ),
      harness: harness,
      size: _phone,
    );
    expect(harness.adapter.to('GET', '/promotions/quote').single.query, {
      'type': 'SPONSOR',
      'amount': 500000,
    });
    expect(_textOf(tester, 'fee-total'), '৳5,500');
    await _tap(tester, find.byKey(const ValueKey<String>('phone-open')));
    await tester.enterText(
      find.byKey(const ValueKey<String>('phone-number')),
      '০১৭০০০০০০৭৭',
    );
    await tester.pump();
    final next = find.byKey(const ValueKey<String>('phone-next'));
    await _tap(tester, next);
    await tester.enterText(
      find.byKey(const ValueKey<String>('phone-code')),
      '123456',
    );
    await tester.pump();
    await _tap(tester, next);
    expect(
      harness.adapter.to('POST', '/promotions/phone/start').single.jsonBody,
      <String, dynamic>{'phone': '01700000077'},
    );
    expect(
      harness.adapter.to('POST', '/promotions/phone/verify').single.jsonBody,
      <String, dynamic>{'challenge_id': 'ch-1', 'code': '123456'},
    );
    expect(_textOf(tester, 'fee-total'), '৳5,000');
    expect(find.byKey(const ValueKey<String>('phone-unlock')), findsNothing);
    expectNoOverflow(tester);
  });

  testWidgets('a made deal under review says so', (tester) async {
    final harness = _harness(mine: _mine(held: <String>['d-1']));
    await pumpCommerceScreen(
      tester,
      const Column(
        children: <Widget>[
          MadeDealFee(
            dealId: 'd-1',
            creatorPaisa: 100000,
            feePaisa: 10000,
            promotionId: 'promo-used',
          ),
        ],
      ),
      harness: harness,
      size: _phone,
    );
    expect(find.byKey(const ValueKey<String>('fee-review')), findsOneWidget);
  });

  testWidgets('a made deal without an offer asks for none', (tester) async {
    final quiet = _harness();
    await pumpCommerceScreen(
      tester,
      const MadeDealFee(dealId: 'd-2', creatorPaisa: 100000, feePaisa: 10000),
      harness: quiet,
      size: _phone,
    );
    expect(quiet.adapter.to('GET', '/promotions/mine'), isEmpty);
  });

  testWidgets('a TrxID pays for the picked pack', (tester) async {
    final harness = _harness();
    harness.adapter.onJson('POST', '/billing/packs/pay', <String, dynamic>{});
    await pumpCommerceScreen(
      tester,
      const WorkstationScreen(),
      harness: harness,
      size: _phone,
    );
    final submit = find.byKey(const ValueKey<String>('mp.submit'));
    await scrollTo(tester, submit);
    await _tap(tester, find.byKey(const ValueKey<String>('pack-calls_100')));
    await _tap(tester, submit);
    expect(find.text(manualPaymentEn['mp.invalidPayer']!), findsOneWidget);
    expect(harness.adapter.to('POST', '/billing/packs/pay'), isEmpty);

    await tester.enterText(
      find.byKey(const ValueKey<String>('mp.payer')),
      '01700000077',
    );
    await tester.enterText(
      find.byKey(const ValueKey<String>('mp.trx')),
      '8n7a6d5c4b',
    );
    // Reading the top of the page again keeps what was typed.
    await tester.drag(find.byType(Scrollable).first, const Offset(0, 4000));
    await settle(tester);
    expect(submit.hitTestable(), findsNothing);
    await tester.drag(find.byType(Scrollable).first, const Offset(0, -4000));
    await settle(tester);
    await _tap(tester, submit);
    expect(
      harness.adapter.to('POST', '/billing/packs/pay').single.jsonBody,
      <String, dynamic>{
        'pack_code': 'calls_100',
        'method': 'BKASH',
        'payer_number': '01700000077',
        'trx_id': '8N7A6D5C4B',
      },
    );
    expect(_textOf(tester, 'pack-note'), feesEn['fee.paid']);
    expectNoOverflow(tester);
  });

  testWidgets('Google Play: the token goes to the server, never a TrxID form', (
    tester,
  ) async {
    final store = _FakeStore();
    addTearDown(store.out.close);
    final harness = _harness(shelf: _shelf(play: true), store: store);
    harness.adapter.onJson(
      'POST',
      '/billing/packs/play-verify',
      <String, dynamic>{'consumed': true},
    );
    await pumpCommerceScreen(
      tester,
      const WorkstationScreen(),
      harness: harness,
      size: _phone,
    );
    final buy = find.byKey(const ValueKey<String>('buy-sms_200'));
    await scrollTo(tester, buy);
    expect(store.resent, isPositive);
    expect(find.byKey(const ValueKey<String>('mp.trx')), findsNothing);
    await _tap(tester, buy);
    expect(store.bought, <String>['sms_200']);

    store.out.add(
      const PlayPurchase(
        productId: 'sms_200',
        token: 'token-1',
        state: PlayPurchaseState.paid,
      ),
    );
    await settle(tester);
    expect(
      harness.adapter.to('POST', '/billing/packs/play-verify').single.jsonBody,
      <String, dynamic>{'purchase_token': 'token-1', 'product_id': 'sms_200'},
    );
    await scrollTo(tester, find.byKey(const ValueKey<String>('pack-note')));
    expect(_textOf(tester, 'pack-note'), feesEn['fee.playDone']);
    expectNoOverflow(tester);
  });

  testWidgets('an SMS or call limit leads to Workstation', (tester) async {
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
    expect(find.byType(WorkstationScreen), findsOneWidget);
  });
}
