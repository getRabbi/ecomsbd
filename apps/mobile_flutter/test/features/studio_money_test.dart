import 'package:ecomsbd/data/market/money.dart';
import 'package:ecomsbd/data/market/withdraw.dart';
import 'package:ecomsbd/features/market_money/money_card.dart';
import 'package:ecomsbd/features/market_money/withdraw_screen.dart';
import 'package:ecomsbd/features/market_v2/mv_ui.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'commerce_harness.dart';
import 'market_v2_harness.dart';

/// The money card in every state and the withdraw page: on a 360 and a 412 wide phone, in
/// both languages, at normal and large text. Nothing overflows, one button each.
const List<Size> _phones = <Size>[Size(360, 800), Size(412, 915)];
const List<double> _scales = <double>[1, 1.3];

J _balance(String? state, {int available = 1845000}) => <String, dynamic>{
  'available_paisa': available,
  'payout_pending_paisa': 0,
  'owed_paisa': 12000,
  'min_payout_paisa': 100000,
  'payout_fee_bps': 150,
  'cooldown_days': 7,
  'state': ?state,
  'next_payout_at': ahead(const Duration(days: 3)),
  'method_ready_at': ahead(const Duration(hours: 20)),
  if (state == 'FAILED' || state == 'IN_PROGRESS')
    'current': <String, dynamic>{
      'id': 'op-1',
      'status': state == 'FAILED' ? 'FAILED' : 'PROCESSING',
      'amount_paisa': 100000,
      'fee_paisa': 1500,
      'net_paisa': 98500,
      'destination': 'BKASH 01700••••98',
      'note': 'The number did not accept it',
      'created_at': ago(const Duration(hours: 4)),
    },
};

J _summary(J? balance, {String mode = 'ESCROW', bool method = true}) =>
    <String, dynamic>{
      'settlement_mode': mode,
      'statements': <String, dynamic>{},
      'receive_method': <String, dynamic>{
        'set': method,
        'masked': method ? 'BKASH 01700••••98' : null,
      },
      'balance': ?balance,
    };

void main() {
  for (final phone in _phones) {
    for (final scale in _scales) {
      for (final locale in AppLocale.values) {
        final where = '${phone.width.round()} ${locale.name} $scale';

        testWidgets('the money card, every state ($where)', (tester) async {
          final acts = <CardAct>[];
          await pumpV2(
            tester,
            SingleChildScrollView(
              child: Column(
                children: <Widget>[
                  for (final state in payoutStates)
                    MoneyCard(
                      summary: MoneySummary.fromJson(
                        _summary(_balance(state), method: state != 'NO_METHOD'),
                      ),
                      now: DateTime.now(),
                      onAct: acts.add,
                      onSeePayments: () {},
                    ),
                  MoneyCard(
                    summary: MoneySummary.fromJson(
                      _summary(null, mode: 'DIRECT'),
                    ),
                    now: DateTime.now(),
                    onAct: acts.add,
                    onSeePayments: () {},
                  ),
                ],
              ),
            ),
            locale: locale,
            scale: scale,
            size: phone,
          );
          final texts = await walk(tester, <String>[
            for (final state in payoutStates) 'money-card-$state',
            'money-card-DIRECT',
          ]);
          // Every key has words, and every gap in them is filled.
          expect(texts.where((text) => text.startsWith('wd.')), isEmpty);
          expect(texts.where((text) => text.contains('{')), isEmpty);
          expect(byKey('money-act'), findsNWidgets(payoutStates.length));

          bool open(String state) =>
              tester
                  .widget<MvButton>(
                    find.descendant(
                      of: byKey('money-card-$state'),
                      matching: byKey('money-act'),
                    ),
                  )
                  .onPressed !=
              null;
          expect(
            <String>[
              for (final state in payoutStates)
                if (open(state)) state,
            ]..sort(),
            <String>[
              'FAILED',
              'IN_PROGRESS',
              'NOT_VERIFIED',
              'NO_METHOD',
              'READY',
            ],
          );
          // Shops pay straight: what is due, and nothing about taking money out.
          expect(
            find.descendant(
              of: byKey('money-card-DIRECT'),
              matching: byKey('money-act'),
            ),
            findsNothing,
          );
          expect(
            find.descendant(
              of: byKey('money-card-DIRECT'),
              matching: byKey('money-payments'),
            ),
            findsOneWidget,
          );
          expect(acts, isEmpty);
          await leave(tester);
        });

        testWidgets('the withdraw page ($where)', (tester) async {
          final api = await pumpV2(
            tester,
            const WithdrawScreen(),
            locale: locale,
            scale: scale,
            size: phone,
            routes: (api) => api
              ..onJson(
                'GET',
                '/market/money/summary',
                _summary(_balance('READY')),
              )
              ..onJson('POST', '/market/payout-requests', <String, dynamic>{
                'id': 'op-2',
                'status': 'REQUESTED',
                'amount_paisa': 100000,
                'fee_paisa': 1500,
                'net_paisa': 98500,
                'destination': 'BKASH 01700••••98',
                'created_at': ago(Duration.zero),
              }),
          );
          expect(tester.takeException(), isNull);
          await press(tester, 'pick-100000');
          expect(
            tester.widget<TextField>(byKey('withdraw-amount')).controller!.text,
            '1000',
          );
          final texts = await walk(tester, const <String>[]);
          final bangla = locale == AppLocale.bn;
          expect(texts, contains(bangla ? '৳৯৮৫' : '৳985'));
          expect(texts, contains(bangla ? '৳১৫' : '৳15'));
          expect(texts.where((text) => text.startsWith('wd.')), isEmpty);

          await press(tester, 'withdraw-send');
          final sent = api.to('POST', '/market/payout-requests').single;
          expect(sent.jsonBody['amount_paisa'], 100000);
          expect(sent.jsonBody['expected_fee_paisa'], 1500);
          expect(
            '${sent.jsonBody['request_key']}',
            matches(RegExp(r'^[A-Za-z0-9_-]{8,64}$')),
          );
          expect(byKey('withdraw-sent'), findsOneWidget);
          expect(tester.takeException(), isNull);
          await leave(tester);
        });
      }
    }
  }

  group('the withdraw page', () {
    Future<FakeApiAdapter> open(
      WidgetTester tester, {
      required J summary,
      FakeReply Function(RecordedRequest)? answer,
    }) => pumpV2(
      tester,
      const WithdrawScreen(),
      routes: (api) {
        api.onJson('GET', '/market/money/summary', summary);
        if (answer != null) api.on('POST', '/market/payout-requests', answer);
      },
    );

    testWidgets('a sum outside the limits cannot be sent', (tester) async {
      final api = await open(tester, summary: _summary(_balance('READY')));
      for (final typed in <String>['999', '18451', '', '০']) {
        await tester.enterText(byKey('withdraw-amount'), typed);
        await settle(tester, frames: 3);
        await tester.tap(byKey('withdraw-send'), warnIfMissed: false);
        await settle(tester, frames: 3);
      }
      expect(api.to('POST', '/market/payout-requests'), isEmpty);
      await leave(tester);
    });

    testWidgets('another fee is shown first, then sent as a new request', (
      tester,
    ) async {
      var calls = 0;
      final api = await open(
        tester,
        summary: _summary(_balance('READY')),
        answer: (request) {
          calls += 1;
          if (calls == 1) {
            return const FakeReply(<String, dynamic>{
              'code': 'CONFLICT',
              'message_en': 'The fee has changed',
              'message_bn': 'ফি বদলেছে',
              'retryable': false,
              'details': <String, dynamic>{
                'reason': 'fee_changed',
                'fee_bps': 200,
                'fee_paisa': 2000,
              },
            }, statusCode: 409);
          }
          return FakeReply(<String, dynamic>{
            'id': 'op-3',
            'status': 'REQUESTED',
            'amount_paisa': 100000,
            'fee_paisa': 2000,
            'net_paisa': 98000,
            'created_at': ago(Duration.zero),
          });
        },
      );
      await press(tester, 'pick-100000');
      await press(tester, 'withdraw-send');
      expect(byKey('withdraw-sent'), findsNothing);
      await bring(tester, 'withdraw-fee-changed');
      await press(tester, 'withdraw-send');
      final sent = api.to('POST', '/market/payout-requests');
      expect(sent, hasLength(2));
      expect(sent.last.jsonBody['expected_fee_paisa'], 2000);
      expect(
        sent.last.jsonBody['request_key'],
        isNot(sent.first.jsonBody['request_key']),
      );
      expect(byKey('withdraw-sent'), findsOneWidget);
      await leave(tester);
    });

    testWidgets('a lost answer is asked again with the same key', (
      tester,
    ) async {
      final api = await open(
        tester,
        summary: _summary(_balance('READY')),
        answer: (_) => const FakeReply(<String, dynamic>{
          'code': 'UNAVAILABLE',
          'message_en': 'Try again',
          'message_bn': 'আবার চেষ্টা করুন',
          'retryable': true,
        }, statusCode: 503),
      );
      await press(tester, 'withdraw-send');
      await press(tester, 'withdraw-send');
      final keys = <Object?>{
        for (final request in api.to('POST', '/market/payout-requests'))
          request.jsonBody['request_key'],
      };
      expect(keys, hasLength(1));
      expect(byKey('withdraw-sent'), findsNothing);
      await leave(tester);
    });

    for (final (name, summary) in <(String, J)>[
      ('the seven days are not over', _summary(_balance('COOLDOWN'))),
      ('one is on its way', _summary(_balance('IN_PROGRESS'))),
      ('shops pay straight', _summary(_balance('READY'), mode: 'DIRECT')),
      ('an older server has no balance', _summary(null)),
    ]) {
      testWidgets('no form while $name', (tester) async {
        await open(tester, summary: summary);
        expect(byKey('withdraw-closed'), findsOneWidget);
        expect(byKey('withdraw-amount'), findsNothing);
        expect(byKey('withdraw-send'), findsNothing);
        await leave(tester);
      });
    }
  });
}
