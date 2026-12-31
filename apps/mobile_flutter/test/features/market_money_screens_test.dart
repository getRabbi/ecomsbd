import 'package:ecomsbd/app/providers.dart';
import 'package:ecomsbd/data/auth/auth_controller.dart';
import 'package:ecomsbd/data/auth/auth_models.dart';
import 'package:ecomsbd/data/market/money.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/market_money/creator_payments.dart';
import 'package:ecomsbd/features/market_money/seller_money_screen.dart';
import 'package:ecomsbd/features/market_money/withdraw_screen.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/money_strings.dart';
import 'package:ecomsbd/l10n/studio_final_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../data/auth_harness.dart';
import '../helpers.dart';
import 'commerce_harness.dart';

/// V5 Phase M4 screens on the phone (WP-M4.5):
///
/// * the seller's Creators → Money: statements with where to pay and Mark
///   paid, fee invoices;
/// * the creator's payments in Earnings: the receive number and Received;
/// * every screen fits 360×800 in English and Bangla.

AccountProfile _profile(String kind) =>
    AccountProfile.fromJson(<String, dynamic>{
      'user_id': 'user-1',
      'session_id': 'session-1',
      'masked_phone': null,
      'display_name': 'Rima',
      'locale': 'en',
      'tenant_id': 'ws-1',
      'role': 'OWNER',
      'permissions': const <String>[
        'market.view',
        'market.manage',
        'market.money',
      ],
      'needs_onboarding': false,
      'market_available': true,
      'market_creator_signup': true,
      'tenants': <Map<String, dynamic>>[
        <String, dynamic>{
          'id': 'ws-1',
          'name': 'Rima',
          'role': 'OWNER',
          'onboarding_complete': true,
          'kind': kind,
        },
      ],
    });

class _Profiled extends AuthController {
  _Profiled(super.repository, AccountProfile profile)
    : super(providerSignIn: FakeProviderSignIn()) {
    state = AuthState(stage: AuthStage.ready, profile: profile);
  }
}

Future<AuthHarness> _pump(
  WidgetTester tester,
  Widget home, {
  AppLocale locale = AppLocale.en,
  String kind = 'SELLER',
  void Function(AuthHarness)? routes,
}) async {
  final auth = AuthHarness();
  routes?.call(auth);
  final controller = _Profiled(auth.repository, _profile(kind));
  tester.view.physicalSize = referencePhone * 3;
  tester.view.devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  addTearDown(() async {
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump();
    if (controller.mounted) controller.dispose();
    auth.dispose();
    activeAppLocale = AppLocale.en;
  });
  activeAppLocale = locale;
  await tester.pumpWidget(
    ProviderScope(
      key: UniqueKey(),
      overrides: <Override>[
        effectsModeProvider.overrideWith((ref) => EffectsMode.reduced),
        authControllerProvider.overrideWith((ref) => controller),
        moneyRepositoryProvider.overrideWithValue(
          MoneyRepository(auth.repository.api),
        ),
      ],
      child: MaterialApp(
        theme: buildEcomsbdTheme(),
        locale: locale.locale,
        supportedLocales: const <Locale>[Locale('bn'), Locale('en')],
        localizationsDelegates: const <LocalizationsDelegate<Object>>[
          AppStrings.delegate,
          GlobalMaterialLocalizations.delegate,
          GlobalWidgetsLocalizations.delegate,
          GlobalCupertinoLocalizations.delegate,
        ],
        home: home,
      ),
    ),
  );
  await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
  return auth;
}

Map<String, dynamic> _statement({
  String state = 'OPEN',
  String counterpart = 'Rima Styles With A Long Display Name (@rimastyles)',
}) => <String, dynamic>{
  'id': 'st-1',
  'period_start': '2026-12-04T04:00:00Z',
  'period_end': '2026-12-11T04:00:00Z',
  'commission_count': 2,
  'gross_paisa': 2000000,
  'credit_paisa': 0,
  'clawback_paisa': 10000,
  'amount_paisa': 1990000,
  'tds_paisa': 0,
  'state': state,
  'trx_ref': state == 'PAID_MARKED' ? 'AB123' : null,
  'due_at': '2026-12-18T04:00:00Z',
  'counterpart': counterpart,
};

void main() {
  test('every money string has English and Bangla', () {
    expect(moneyBn.keys.toSet(), moneyEn.keys.toSet());
    for (final value in moneyBn.values) {
      expect(value.trim(), isNotEmpty);
    }
  });

  test('statement actions and the line a seller pays to', () {
    expect(canMarkPaid('OPEN') && canMarkPaid('OVERDUE'), isTrue);
    expect(canMarkPaid('PAID_MARKED') || canMarkPaid('SETTLED'), isFalse);
    expect(canConfirm('PAID_MARKED') && !canConfirm('DISPUTED'), isTrue);
    expect(
      payToLine(<String, dynamic>{'kind': 'NAGAD', 'number': '01700000098'}),
      'Nagad 01700000098',
    );
    expect(
      payToLine(<String, dynamic>{
        'kind': 'BANK',
        'bank_name': 'City Bank',
        'account_name': 'Rima',
        'account_number': '123456789',
      }),
      'City Bank · Rima · 123456789',
    );
  });

  test('how a payment was sent, as the web writes and reads it', () {
    expect(paidRef('BKASH', ' 8N7A2X '), 'bKash 8N7A2X');
    expect(paidRef('CASH', ''), 'Cash');
    expect(paidRef(null, ''), isNull);
    expect(paidRef('BANK', 'x' * 60), hasLength(40));
    expect(paidLine('bKash 8N7A2X'), 'bKash · TrxID: 8N7A2X');
    expect(paidLine('Cash'), 'Cash');
    expect(paidLine('8N7A2X'), 'TrxID: 8N7A2X');
    expect(paidLine('Banker 12'), 'TrxID: Banker 12');
  });

  for (final locale in AppLocale.values) {
    testWidgets('seller money fits 360×800 (${locale.name})', (tester) async {
      await _pump(
        tester,
        const SellerMoneyScreen(),
        locale: locale,
        routes: (auth) {
          auth.adapter.onJson('GET', '/market/money/summary', <String, dynamic>{
            'settlement_mode': 'DIRECT',
            'disputes_enabled': true,
            'overdue': true,
            'statements': <String, dynamic>{},
          });
          auth.adapter.onJson('GET', '/market/statements', <String, dynamic>{
            'items': <Map<String, dynamic>>[_statement(state: 'OVERDUE')],
          });
          auth.adapter.onJson('GET', '/market/fee-invoices', <String, dynamic>{
            'items': <Map<String, dynamic>>[
              <String, dynamic>{
                'id': 'fee-1',
                'month': '2026-11',
                'amount_paisa': 2000,
                'state': 'OPEN',
                'due_at': '2026-12-16T04:00:00Z',
              },
            ],
          });
        },
      );
      expect(tester.takeException(), isNull);
      final strings = locale == AppLocale.bn ? moneyBn : moneyEn;
      expect(find.text(strings['money.overdue']!), findsOneWidget);
      expect(find.textContaining('2026-11'), findsOneWidget);
    });
  }

  testWidgets('the seller sees where to pay and marks a statement paid', (
    tester,
  ) async {
    final auth = await _pump(
      tester,
      const SellerMoneyScreen(),
      routes: (auth) {
        auth.adapter.onJson('GET', '/market/money/summary', <String, dynamic>{
          'settlement_mode': 'DIRECT',
          'disputes_enabled': false,
          'statements': <String, dynamic>{},
        });
        auth.adapter.onJson('GET', '/market/statements', <String, dynamic>{
          'items': <Map<String, dynamic>>[_statement()],
        });
        auth.adapter.onJson('GET', '/market/statements/st-1', <String, dynamic>{
          ..._statement(),
          'pay_to': <String, dynamic>{'kind': 'BKASH', 'number': '01700000099'},
          'commissions': <Map<String, dynamic>>[
            <String, dynamic>{'id': 'c1', 'order_number': 'NF-0042'},
          ],
        });
        auth.adapter.onJson('GET', '/market/fee-invoices', <String, dynamic>{
          'items': <Map<String, dynamic>>[],
        });
        auth.adapter.onJson(
          'POST',
          '/market/statements/st-1/mark-paid',
          <String, dynamic>{..._statement(state: 'PAID_MARKED')},
        );
      },
    );
    await tester.tap(find.textContaining(moneyEn['money.state.OPEN']!));
    await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
    expect(find.textContaining('bKash 01700000099'), findsOneWidget);
    expect(find.textContaining('NF-0042'), findsOneWidget);
    await tester.enterText(find.byType(TextField).last, 'AB123');
    await tester.tap(find.byKey(const ValueKey<String>('paid-method')));
    await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
    await tester.tap(find.text(moneyEn['money.payMethod.NAGAD']!).last);
    await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
    await tester.tap(find.text(moneyEn['money.markPaid']!));
    await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
    expect(
      auth.adapter
          .to('POST', '/market/statements/st-1/mark-paid')
          .single
          .jsonBody,
      <String, dynamic>{'trx_ref': 'Nagad AB123'},
    );
    expect(tester.takeException(), isNull);
  });

  for (final locale in AppLocale.values) {
    for (final (bps, fee) in <(int?, int?)>[
      (null, null),
      (0, 0),
      (250, 1251),
    ]) {
      testWidgets('the balance says what a withdrawal costs (${locale.name}, '
          '$bps)', (tester) async {
        await _pump(
          tester,
          const WithdrawScreen(),
          locale: locale,
          kind: 'CREATOR',
          routes: (auth) {
            auth.adapter
              ..onJson('GET', '/market/money/summary', <String, dynamic>{
                'settlement_mode': 'ESCROW',
                'disputes_enabled': false,
                'statements': <String, dynamic>{},
                'receive_method': <String, dynamic>{
                  'set': true,
                  'masked': 'BKASH 01700••••98',
                },
                // An older server: no state, no limits.
                'balance': <String, dynamic>{
                  'available_paisa': 50020,
                  'payout_fee_bps': ?bps,
                  'payout_fee_paisa': ?fee,
                },
              })
              ..onJson('GET', '/market/statements', <String, dynamic>{
                'items': <Map<String, dynamic>>[],
              });
          },
        );
        expect(tester.takeException(), isNull);
        final bangla = locale == AppLocale.bn;
        final t = bangla ? studioFinalBn : studioFinalEn;
        expect(
          find.text(
            t['wd.have']!.replaceAll(
              '{amount}',
              bangla ? '৳৫০০.২০' : '৳500.20',
            ),
          ),
          findsOneWidget,
        );
        final charged = (bps ?? 0) > 0 ? findsOneWidget : findsNothing;
        expect(
          find.text(
            t['wd.fee']!.replaceAll('{rate}', bangla ? '২.৫%' : '2.5%'),
          ),
          charged,
        );
        expect(find.text(bangla ? '৳৪৮৭.৬৯' : '৳487.69'), charged);
      });
    }
  }

  for (final locale in AppLocale.values) {
    testWidgets(
      'creator payments fit 360×800 and Received is one tap (${locale.name})',
      (tester) async {
        final auth = await _pump(
          tester,
          const Scaffold(
            body: SingleChildScrollView(child: CreatorPaymentsSection()),
          ),
          locale: locale,
          kind: 'CREATOR',
          routes: (auth) {
            auth.adapter.onJson(
              'GET',
              '/market/money/summary',
              <String, dynamic>{
                'settlement_mode': 'DIRECT',
                'disputes_enabled': true,
                'statements': <String, dynamic>{},
                'receive_method': <String, dynamic>{'set': false},
              },
            );
            auth.adapter.onJson('GET', '/market/statements', <String, dynamic>{
              'items': <Map<String, dynamic>>[
                _statement(state: 'PAID_MARKED', counterpart: 'Noor Fashion'),
              ],
            });
            auth.adapter.onJson(
              'POST',
              '/market/statements/st-1/received',
              <String, dynamic>{..._statement(state: 'SETTLED')},
            );
          },
        );
        expect(tester.takeException(), isNull);
        final strings = locale == AppLocale.bn ? moneyBn : moneyEn;
        final studio = locale == AppLocale.bn ? studioFinalBn : studioFinalEn;
        expect(find.text(studio['pm.noneHint']!), findsOneWidget);
        await tester.tap(
          find.textContaining(strings['money.state.PAID_MARKED']!),
        );
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(find.text('TrxID: AB123'), findsOneWidget);
        await tester.tap(find.text(strings['money.received']!));
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(
          auth.adapter.to('POST', '/market/statements/st-1/received'),
          hasLength(1),
        );
        expect(tester.takeException(), isNull);
      },
    );
  }
}
