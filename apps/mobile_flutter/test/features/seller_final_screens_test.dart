import 'dart:convert';
import 'dart:typed_data';

import 'package:ecomsbd/data/market/money.dart';
import 'package:ecomsbd/data/seller/orders.dart';
import 'package:ecomsbd/features/seller/analytics_page.dart';
import 'package:ecomsbd/features/seller/chats_screen.dart';
import 'package:ecomsbd/features/seller/home_tab.dart';
import 'package:ecomsbd/features/seller/orders_tab.dart';
import 'package:ecomsbd/features/seller/pay_screen.dart';
import 'package:ecomsbd/features/seller/payments_tab.dart';
import 'package:ecomsbd/features/seller/plans_page.dart';
import 'package:ecomsbd/features/seller/post_screen.dart';
import 'package:ecomsbd/features/seller/review_screen.dart';
import 'package:ecomsbd/features/seller/settings_page.dart';
import 'package:ecomsbd/features/seller/shop_screen.dart';
import 'package:ecomsbd/features/seller/work_tab.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/seller_final_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'commerce_harness.dart';
import 'market_v2_harness.dart';
import 'seller_final_harness.dart';

/// Seller app final on the phone: every screen of the shop fits a small phone in English and
/// Bangla, also with larger letters (M2), what is pressed is big enough (M3), and the money
/// screens do what they say.

/// One dot of a picture: the photo picker's answer.
final Uint8List _dot = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
);

final RegExp _bareKey = RegExp(r'^(s|sl|mv|sf|ls|net|hire|an)\.[\w.-]+$');
BroughtOrder _at(String step) => BroughtOrders.fromJson(
  ordersJson(<J>[broughtJson('9', step)]),
).items.single;

final BroughtOrder _toCall = BroughtOrders.fromJson(
  ordersJson(<J>[broughtJson('1', 'confirm')]),
).items.single;

final RegExp _latinSum = RegExp('৳[0-9]');

/// D2: a shop reads product, job and payment.
final RegExp _notAShop = RegExp(
  r'\b(deals?|listings?|statements?|hires|(a|the) hire)\b|ডিল|লিস্টিং|স্টেটমেন্ট|হায়ার',
  caseSensitive: false,
);

/// Nothing said is a bare key, and money in Bangla has Bangla digits.
void _wellSaid(Set<String> texts, AppLocale locale) {
  for (final text in texts) {
    expect(text.trim(), isNot(matches(_bareKey)));
    expect(text, isNot(contains(_notAShop)));
    if (locale == AppLocale.bn) expect(text, isNot(contains(_latinSum)));
  }
}

/// M3: what can be pressed is at least 44 px, on the part of the page that shows.
Future<void> _bigEnough(WidgetTester tester) async {
  final handle = tester.ensureSemantics();
  await expectLater(
    tester,
    meetsGuideline(
      const MinimumTapTargetGuideline(
        size: Size(44, 44),
        link: 'docs/build/SELLER_FINAL_PROMPT.md, M3',
      ),
    ),
  );
  handle.dispose();
}

Future<void> _opens(WidgetTester tester, String key, Finder page) async {
  await press(tester, key);
  expect(page, findsOneWidget, reason: key);
  Navigator.of(tester.element(page)).pop();
  await rest(tester);
}

String _w(String key, [AppLocale locale = AppLocale.en]) =>
    (locale == AppLocale.bn ? sellerFinalBn : sellerFinalEn)[key]!;

void main() {
  // The three screens of the brief: two widths, two languages, two sizes of letters.
  for (final size in <Size>[narrowPhone, widePhone]) {
    for (final locale in AppLocale.values) {
      for (final scale in <double>[1, 1.3]) {
        final how = '${size.width.round()} px, ${locale.name}, text × $scale';

        testWidgets('Home: what waits, sales, creators ($how)', (tester) async {
          await pumpSeller(
            tester,
            SellerHomeTab(onNavigate: (_) {}),
            locale: locale,
            scale: scale,
            size: size,
          );
          await _bigEnough(tester);
          final texts = await walk(tester, <String>[
            'shop-line',
            'home-needs',
            'home-sales',
            'home-creators',
            'home-post',
          ]);
          _wellSaid(texts, locale);
          expect(
            texts,
            contains(locale == AppLocale.bn ? '৳১৪,৮০,০০০' : '৳14,80,000'),
          );
          await leave(tester);
        });

        testWidgets('Home of a new shop: four steps, one strong button '
            '($how)', (tester) async {
          await pumpSeller(
            tester,
            SellerHomeTab(onNavigate: (_) {}),
            locale: locale,
            scale: scale,
            size: size,
            routes: (api) => api.onJson(
              'GET',
              '/market/seller-home',
              homeJson(
                sold: false,
                needs: <J>[],
                missing: <String>['logo', 'about', 'blue_tick'],
                start: <String, bool>{
                  'account': true,
                  'shop_page': false,
                  'product': false,
                  'invites': false,
                },
              ),
            ),
          );
          await _bigEnough(tester);
          final texts = await walk(tester, <String>[
            'step-account',
            'step-shop_page',
            'step-product',
            'step-invites',
          ]);
          _wellSaid(texts, locale);
          expect(byKey('first-shop_page'), findsOneWidget);
          expect(byKey('first-product'), findsNothing);
          expect(byKey('home-needs'), findsNothing);
          await leave(tester);
        });

        testWidgets('Home without a live product asks for one first ($how)', (
          tester,
        ) async {
          final went = <String>[];
          await pumpSeller(
            tester,
            SellerHomeTab(onNavigate: went.add),
            locale: locale,
            scale: scale,
            size: size,
            routes: (api) => api.onJson(
              'GET',
              '/market/seller-home',
              homeJson(
                sold: false,
                needs: <J>[],
                missing: <String>[],
                start: <String, bool>{
                  'account': true,
                  'shop_page': true,
                  'product': true,
                  'invites': false,
                },
                selling: <String, int>{'live': 0, 'paused': 1},
              ),
            ),
          );
          _wellSaid(
            await walk(tester, <String>['step-product', 'step-invites']),
            locale,
          );
          // The step was done once and stays done; its button is back.
          expect(byKey('first-invites'), findsNothing);
          await tester.ensureVisible(byKey('first-product'));
          await tester.tap(byKey('first-product'));
          expect(went, <String>['work:products']);
          await leave(tester);

          await pumpSeller(
            tester,
            SellerHomeTab(onNavigate: (_) {}),
            locale: locale,
            scale: scale,
            size: size,
            routes: (api) => api.onJson(
              'GET',
              '/market/seller-home',
              homeJson(
                needs: <J>[],
                missing: <String>[],
                selling: <String, int>{'live': 0},
              ),
            ),
          );
          expect(byKey('need-selling'), findsOneWidget);
          _wellSaid(await walk(tester, <String>['need-selling']), locale);
          await leave(tester);
        });

        testWidgets('Payments: owed, why it is blocked, the list, the bill '
            '($how)', (tester) async {
          await pumpSeller(
            tester,
            const SellerPaymentsTab(),
            locale: locale,
            scale: scale,
            size: size,
            routes: (api) => api.onJson(
              'GET',
              '/market/seller-payments',
              paymentsJson(
                bill: true,
                problems: <J>[
                  payJson(
                    'x1',
                    name: 'Lia Test',
                    state: 'REFUSED',
                    more: <String, dynamic>{
                      'refused': true,
                      'answer_by': '2027-01-06T06:00:00Z',
                    },
                  ),
                ],
              ),
            ),
          );
          await _bigEnough(tester);
          for (final (tab, keys) in <(String, List<String>)>[
            (
              'due',
              <String>['owed', 'pay-blocked', 'pay-list', 'ecomsbd-bill'],
            ),
            ('sent', <String>['sent-s1', 'sent-s2']),
            ('bills', <String>['bill-bill-1']),
            ('problems', <String>['pay-x1']),
          ]) {
            await press(tester, 'tab-$tab');
            _wellSaid(await walk(tester, keys), locale);
            await tester.drag(byKey('seller-payments'), const Offset(0, 6000));
            await rest(tester);
          }
          await leave(tester);
        });

        testWidgets(
          'Pay: "it did not come" is answered on the payment ($how)',
          (tester) async {
            final api = await pumpSeller(
              tester,
              const PayScreen(paymentId: 'x1'),
              locale: locale,
              scale: scale,
              size: size,
              routes: (api) => api
                ..onJson(
                  'GET',
                  '/market/seller-payments',
                  paymentsJson(
                    problems: <J>[
                      payJson(
                        'x1',
                        name: 'Lia Test',
                        state: 'REFUSED',
                        more: <String, dynamic>{
                          'refused': true,
                          'dispute_id': 'd1',
                          'answer_by': '2027-01-06T06:00:00Z',
                        },
                      ),
                    ],
                  ),
                )
                ..onJson('GET', '/market/disputes/d1', <String, dynamic>{
                  'events': <J>[
                    <String, dynamic>{
                      'mine': false,
                      'actor_side': 'CREATOR',
                      'body': 'Nothing came',
                    },
                  ],
                })
                ..onJson(
                  'POST',
                  '/market/disputes/d1/events',
                  const <String, dynamic>{},
                ),
            );
            await _bigEnough(tester);
            _wellSaid(await walk(tester, <String>['pay-answer']), locale);
            expect(find.text('Nothing came'), findsOneWidget);
            await tester.enterText(
              find.descendant(
                of: byKey('pay-answer'),
                matching: find.byType(TextField),
              ),
              'I sent it at 3 pm',
            );
            await rest(tester);
            await press(tester, 'pay-answer-send');
            expect(
              api.to('POST', '/market/disputes/d1/events').single.jsonBody,
              <String, dynamic>{
                'action': 'RESPOND',
                'body': 'I sent it at 3 pm',
              },
            );
            expect(
              find.textContaining(_w('s.pay.a.sent', locale).split('{').first),
              findsOneWidget,
            );
            expectNoOverflow(tester);
            await leave(tester);
          },
        );

        testWidgets('Pay: the number, the sum, the TrxID, then the next one '
            '($how)', (tester) async {
          final api = await pumpSeller(
            tester,
            const PayScreen(paymentId: 'w1'),
            locale: locale,
            scale: scale,
            size: size,
          );
          await _bigEnough(tester);
          // D17: the full number, asked for paying.
          expect(
            api.to('GET', '/market/statements/w1').single.query,
            isNot(contains('number')),
          );
          final texts = await walk(tester, <String>['pay-to', 'pay-form']);
          _wellSaid(texts, locale);
          expect(
            texts.contains(
              locale == AppLocale.bn ? '০১৮০০ ০০০ ৪১২' : '01800 000 412',
            ),
            isTrue,
            reason: '$texts',
          );
          await bring(tester, 'pay-trx');
          final field = find.descendant(
            of: byKey('pay-trx'),
            matching: find.byType(TextField),
          );
          expect(tester.widget<TextField>(field).style!.fontSize, 16);
          await tester.enterText(field, '9hk4 t7');
          await rest(tester);
          expect(
            find.textContaining(
              _w('s.pay.note.wrong', locale).split('{').first,
            ),
            findsOneWidget,
          );
          // A Bangla keyboard types Bangla digits.
          await tester.enterText(field, '৯hk4 t7q2lm');
          await rest(tester);
          await press(tester, 'pay-send');
          expect(
            api.to('POST', '/market/statements/w1/mark-paid').single.jsonBody,
            <String, dynamic>{'trx_ref': 'bKash 9HK4T7Q2LM'},
          );
          expect(byKey('pay-done'), findsOneWidget);
          expect(find.textContaining(_w('s.pay.free', locale)), findsOneWidget);
          expectNoOverflow(tester);
          await press(tester, 'pay-next');
          expect(
            tester.widget<PayScreen>(find.byType(PayScreen)).paymentId,
            'w2',
          );
          await leave(tester);
        });
      }
    }
  }

  // Everything else at the smallest width.
  for (final locale in AppLocale.values) {
    for (final scale in <double>[1, 1.3]) {
      final how = '${locale.name}, text × $scale';
      for (final (name, screen, keys) in <(String, Widget, List<String>)>[
        (
          'Work',
          SellerWorkTab(onNavigate: (_) {}),
          <String>['job-hire-1', 'job-hire-2', 'hire-find', 'many-at-once'],
        ),
        (
          'Orders',
          SellerOrdersTab(onNavigate: (_) {}),
          <String>['orders-search', 'call-1', 'send-2', 'orders-add'],
        ),
        (
          'Messages',
          const ChatsScreen(),
          <String>['chats-search', 'chat-thread-1', 'chat-thread-2'],
        ),
        (
          'Post a product',
          const PostProductScreen(),
          <String>[
            'product-pick',
            'post-rate',
            'join-OPEN',
            'join-APPROVAL',
            'post-say',
            'post-options',
          ],
        ),
        (
          'Look at a draft',
          const ReviewScreen(hireId: 'hire-1'),
          <String>['draft-film', 'review-deadline'],
        ),
        (
          'Shop page',
          const ShopScreen(),
          <String>['shop-parts', 'door-plan', 'door-settings'],
        ),
        (
          'Sales by creators',
          const SellerAnalyticsPage(),
          <String>['analytics-chart', 'analytics-funnel', 'analytics-when'],
        ),
        (
          'Plans',
          const PlansPage(),
          <String>['plan-calc', 'plan-free', 'plan-starter', 'plan-pro'],
        ),
        (
          'Settings',
          const SellerSettingsPage(),
          <String>['set-alerts', 'set-language', 'set-sign-out'],
        ),
        (
          'Call a buyer',
          CallBuyerScreen(order: _toCall),
          <String>['call-now', 'call-yes'],
        ),
        (
          'Send an order',
          SendOrderScreen(order: _at('ship')),
          <String>['send-go'],
        ),
        (
          'An order on its way',
          BroughtOrderScreen(order: _at('way')),
          <String>['order-delivered'],
        ),
        ('Add an order', const AddOrderScreen(), <String>['add-product']),
        for (final part in <String>[
          'who',
          'phone',
          'page',
          'cover',
          'about',
          'city',
          'tick',
        ])
          (
            'Shop page, $part',
            ShopScreen(part: part),
            <String>[part == 'tick' ? 'shop-parts' : 'shop-edit-$part'],
          ),
        (
          'Pay the bill',
          const BillPayScreen(
            bill: FeeInvoice(
              id: 'bill-1',
              month: '2026-12',
              amountPaisa: 75000,
              state: 'OPEN',
            ),
          ),
          <String>[],
        ),
      ]) {
        testWidgets('$name fits 360 px ($how)', (tester) async {
          await pumpSeller(
            tester,
            screen,
            locale: locale,
            scale: scale,
            jobs: true,
            routes: _draft,
          );
          await _bigEnough(tester);
          _wellSaid(await walk(tester, keys), locale);
          await leave(tester);
        });
      }

      testWidgets('a job in every state of its five steps ($how)', (
        tester,
      ) async {
        final states = <(String, J)>[
          ('OFFERED', <String, dynamic>{}),
          ('ACCEPTED', <String, dynamic>{}),
          (
            'CONFIRMED',
            <String, dynamic>{'draft_due_at': ago(const Duration(days: 2))},
          ),
          ('REVISION_REQUESTED', <String, dynamic>{}),
          ('DRAFT_APPROVED', <String, dynamic>{}),
          (
            'PUBLISHED',
            <String, dynamic>{
              'seller_confirm_due_at': ahead(const Duration(days: 2)),
            },
          ),
          ('MEASURING', <String, dynamic>{}),
          ('DISPUTED', <String, dynamic>{}),
          ('SETTLED', <String, dynamic>{}),
          ('DECLINED', <String, dynamic>{}),
          ('EXPIRED', <String, dynamic>{}),
          ('CANCELLED', <String, dynamic>{}),
        ];
        await pumpSeller(
          tester,
          SellerWorkTab(onNavigate: (_) {}),
          locale: locale,
          scale: scale,
          jobs: true,
          routes: (api) => api.onJson('GET', '/hires', <String, dynamic>{
            'items': <J>[
              for (final (i, (state, more)) in states.indexed)
                hireJson('h$i', state, more: more),
            ],
          }),
        );
        final running = await walk(tester, <String>[]);
        _wellSaid(running, locale);
        await tester.drag(byKey('seller-work'), const Offset(0, 9000));
        await rest(tester);
        await press(tester, 'tab-finished');
        _wellSaid(await walk(tester, <String>[]), locale);
        await leave(tester);
      });

      testWidgets('asking for changes fits 360 px ($how)', (tester) async {
        await pumpSeller(
          tester,
          const ReviewScreen(hireId: 'hire-1'),
          locale: locale,
          scale: scale,
          jobs: true,
          routes: _draft,
        );
        await press(tester, 'ask-changes');
        _wellSaid(await walk(tester, <String>['review-words']), locale);
        await leave(tester);
      });

      testWidgets("a creator's sales and a plan to pay for fit 360 px "
          '($how)', (tester) async {
        await pumpSeller(
          tester,
          const SellerAnalyticsPage(),
          locale: locale,
          scale: scale,
        );
        await bring(tester, 'sold-cr-1');
        await press(tester, 'sold-cr-1');
        expect(byKey('creator-sales'), findsOneWidget);
        expectNoOverflow(tester);
        await leave(tester);

        await pumpSeller(
          tester,
          const PlansPage(),
          locale: locale,
          scale: scale,
        );
        await bring(tester, 'plan-pay-pro');
        await press(tester, 'plan-pay-pro');
        expect(byKey('plan-period'), findsOneWidget);
        _wellSaid(await walk(tester, <String>['plan-period']), locale);
        await leave(tester);
      });

      testWidgets('a chat fits 360 px ($how)', (tester) async {
        await pumpSeller(
          tester,
          const ChatScreen(threadId: 'thread-1'),
          locale: locale,
          scale: scale,
          jobs: true,
        );
        await _bigEnough(tester);
        expect(byKey('chat-box'), findsOneWidget);
        expect(byKey('quick-answers'), findsOneWidget);
        expectNoOverflow(tester);
        await leave(tester);
      });
    }
  }

  group('Home', () {
    testWidgets('one read, and five things first', (tester) async {
      final went = <String>[];
      final api = await pumpSeller(tester, SellerHomeTab(onNavigate: went.add));
      expect(
        api.requests.map((r) => r.path).where((p) => p.contains('seller')),
        <String>['/market/seller-home'],
      );
      expect(byKey('need-SEND'), findsOneWidget);
      expect(byKey('need-REVIEW'), findsNothing);
      await tester.tap(find.text(_w('s.home.allN').replaceAll('{n}', '7')));
      await rest(tester);
      await bring(tester, 'need-REVIEW');
      for (final (need, to) in <(String, String)>[
        ('PAY', 'payments:due'),
        ('CALL', 'sellerOrders:confirm'),
        ('SEND', 'sellerOrders:ship'),
        ('REQUEST', 'work:requests'),
      ]) {
        await tester.ensureVisible(byKey('need-$need'));
        await rest(tester);
        await tester.tap(
          find.descendant(
            of: byKey('need-$need'),
            matching: find.bySubtype<ButtonStyleButton>(),
          ),
        );
        await rest(tester);
        // Two creators to pay have no one page: the list.
        expect(went.last, to, reason: need);
      }
      await leave(tester);
    });

    testWidgets('the line of the shop page goes for a week, a change our team '
        'asks for stays', (tester) async {
      await pumpSeller(tester, SellerHomeTab(onNavigate: (_) {}));
      expect(byKey('shop-line'), findsOneWidget);
      await tester.tap(
        find.descendant(
          of: byKey('shop-line'),
          matching: find.byIcon(Icons.close_rounded),
        ),
      );
      await rest(tester);
      expect(byKey('shop-line'), findsNothing);
      await leave(tester);

      await pumpSeller(
        tester,
        SellerHomeTab(onNavigate: (_) {}),
        routes: (api) => api.onJson(
          'GET',
          '/market/seller-home',
          homeJson(status: 'DECLINED'),
        ),
      );
      expect(byKey('shop-line'), findsOneWidget);
      expect(
        find.text('The phone number on the page is another one.'),
        findsOneWidget,
      );
      expect(
        find.descendant(
          of: byKey('shop-line'),
          matching: find.byIcon(Icons.close_rounded),
        ),
        findsNothing,
      );
      await leave(tester);
    });

    testWidgets('nothing waits and nothing sold: said plainly, no zeros', (
      tester,
    ) async {
      await pumpSeller(
        tester,
        SellerHomeTab(onNavigate: (_) {}),
        routes: (api) => api.onJson(
          'GET',
          '/market/seller-home',
          homeJson(needs: <J>[], sold: false, missing: <String>[]),
        ),
      );
      expect(byKey('shop-line'), findsNothing);
      expect(find.text(_w('s.home.nothing')), findsOneWidget);
      expect(find.text(_w('s.home.noSales')), findsOneWidget);
      expect(find.textContaining('৳0'), findsNothing);
      await leave(tester);
    });

    testWidgets('a failed read says so and can be asked again', (tester) async {
      var broken = true;
      final api = await pumpSeller(
        tester,
        SellerHomeTab(onNavigate: (_) {}),
        routes: (api) => api.on(
          'GET',
          '/market/seller-home',
          (_) => broken
              ? const FakeReply(<String, dynamic>{
                  'code': 'NOT_FOUND',
                  'message_en': 'Not here',
                  'message_bn': 'নেই',
                  'retryable': false,
                }, statusCode: 404)
              : FakeReply(homeJson()),
        ),
      );
      expect(find.textContaining('Not here'), findsOneWidget);
      broken = false;
      await tester.tap(find.bySubtype<ButtonStyleButton>().first);
      await rest(tester);
      expect(byKey('home-needs'), findsOneWidget);
      expect(api.to('GET', '/market/seller-home').length, greaterThan(1));
      await leave(tester);
    });

    testWidgets('the blue tick is asked for from the steps', (tester) async {
      final api = await pumpSeller(
        tester,
        SellerHomeTab(onNavigate: (_) {}),
        routes: (api) => api
          ..onJson(
            'GET',
            '/market/seller-home',
            homeJson(
              sold: false,
              missing: <String>['blue_tick'],
              start: <String, bool>{
                'shop_page': false,
                'product': false,
                'invites': false,
              },
            ),
          )
          ..onJson('POST', '/network/verification/submit', <String, dynamic>{
            'status': 'PENDING',
          }),
      );
      await press(tester, 'first-shop_page');
      final posts = api.requests
          .where((r) => r.method == 'POST' && r.path != '/app/last')
          .toList();
      expect(posts.single.path, contains('/network/'));
      await leave(tester);
    });
  });

  group('Payments', () {
    testWidgets('only who may see the money asks for it', (tester) async {
      final api = await pumpSeller(
        tester,
        const SellerPaymentsTab(),
        may: const <String>['market.view', 'market.manage'],
      );
      expect(find.text(_w('s.pay.owner')), findsOneWidget);
      expect(api.to('GET', '/market/seller-payments'), isEmpty);
      await leave(tester);
    });

    testWidgets('a row opens the page that pays; "Problems" only with one', (
      tester,
    ) async {
      await pumpSeller(tester, const SellerPaymentsTab());
      expect(byKey('tab-problems'), findsNothing);
      // The full number is never on the list.
      expect(find.textContaining('01800'), findsNothing);
      await bring(tester, 'pay-w2');
      await tester.tap(
        find.descendant(
          of: byKey('pay-w2'),
          matching: find.bySubtype<ButtonStyleButton>(),
        ),
      );
      await rest(tester);
      expect(tester.widget<PayScreen>(find.byType(PayScreen)).paymentId, 'w2');
      await leave(tester);
    });

    testWidgets('nothing to pay: the day of the next list, no empty list', (
      tester,
    ) async {
      await pumpSeller(
        tester,
        const SellerPaymentsTab(),
        routes: (api) => api.onJson(
          'GET',
          '/market/seller-payments',
          paymentsJson(toPay: <J>[]),
        ),
      );
      expect(byKey('pay-list'), findsNothing);
      expect(byKey('pay-blocked'), findsNothing);
      expect(
        find.textContaining(_w('s.pay.on.none').split('{').first),
        findsOneWidget,
      );
      await leave(tester);
    });
  });

  group('Pay', () {
    Future<void> type(WidgetTester tester, String text) async {
      await bring(tester, 'pay-trx');
      await tester.enterText(
        find.descendant(of: byKey('pay-trx'), matching: find.byType(TextField)),
        text,
      );
      await rest(tester);
    }

    bool mayPress(WidgetTester tester, String key) => tester
        .widgetList<ButtonStyleButton>(
          find.descendant(
            of: byKey(key),
            matching: find.bySubtype<ButtonStyleButton>(),
          ),
        )
        .any((button) => button.onPressed != null);

    testWidgets('a screenshot stands in for the TrxID and goes first', (
      tester,
    ) async {
      final api = await pumpSeller(
        tester,
        const PayScreen(paymentId: 'w1'),
        overrides: photos(_dot),
      );
      await bring(tester, 'pay-send');
      expect(mayPress(tester, 'pay-send'), isFalse);
      await press(tester, 'pay-shot');
      // A wrong TrxID beside it is not sent.
      await type(tester, '9HK4');
      expect(mayPress(tester, 'pay-send'), isFalse);
      await type(tester, '');
      await press(tester, 'pay-send');
      expect(
        api.requests.where((r) => r.method == 'POST').map((r) => r.path),
        <String>[
          '/market/statements/w1/proof',
          '/market/statements/w1/mark-paid',
        ],
      );
      await leave(tester);
    });

    testWidgets('the server says no: nothing is called paid', (tester) async {
      await pumpSeller(
        tester,
        const PayScreen(paymentId: 'w1'),
        routes: (api) => api.on(
          'POST',
          '/market/statements/w1/mark-paid',
          (_) => const FakeReply(<String, dynamic>{
            'code': 'CONFLICT',
            'message_en': 'Already marked',
            'message_bn': 'আগেই জানানো হয়েছে',
            'retryable': false,
          }, statusCode: 409),
        ),
      );
      await type(tester, '9HK4T7Q2LM');
      await press(tester, 'pay-send');
      expect(byKey('pay-done'), findsNothing);
      expect(find.textContaining('Already marked'), findsOneWidget);
      await leave(tester);
    });

    testWidgets('no number yet: a message instead of a made-up one', (
      tester,
    ) async {
      await pumpSeller(tester, const PayScreen(paymentId: 'w3'));
      expect(byKey('pay-to'), findsNothing);
      expect(
        find.text(_w('s.pay.message').replaceAll('{name}', 'Tania')),
        findsOneWidget,
      );
      await leave(tester);
    });

    testWidgets('a sent one is looked at without the full number', (
      tester,
    ) async {
      final api = await pumpSeller(
        tester,
        const PayScreen(paymentId: 's1'),
        routes: (api) => api.onJson(
          'GET',
          '/market/seller-payments/s1',
          payJson(
            's1',
            state: 'SENT',
            more: <String, dynamic>{
              'sent_at': '2026-12-31T10:00:00Z',
              'check_until': '2027-01-07T10:00:00Z',
              'trx_ref': 'bKash 9HK4T7Q2LM',
            },
          ),
        ),
      );
      expect(byKey('pay-screen-sent'), findsOneWidget);
      expect(byKey('pay-to'), findsNothing);
      for (final look in api.to('GET', '/market/statements/s1')) {
        expect(look.query['number'], anyOf(false, 'false'));
      }
      await leave(tester);
    });

    testWidgets('a job is paid on its own address', (tester) async {
      final api = await pumpSeller(
        tester,
        const PayScreen(paymentId: 'j1'),
        jobs: true,
        routes: (api) => api
          ..onJson('GET', '/hires/hire-1', <String, dynamic>{
            ...hireJson('hire-1', 'SETTLED'),
            'pay_to': bkash,
          })
          ..onJson(
            'POST',
            '/hires/hire-1/milestones/j1/paid',
            <String, dynamic>{'ok': true},
          ),
      );
      expect(byKey('pay-shot'), findsNothing);
      await type(tester, '9HK4T7Q2LM');
      await press(tester, 'pay-send');
      expect(
        api.to('POST', '/hires/hire-1/milestones/j1/paid').single.jsonBody,
        <String, dynamic>{'trx_ref': 'bKash 9HK4T7Q2LM'},
      );
      await leave(tester);
    });
  });

  group('Work', () {
    testWidgets('D9: without paid jobs there is no such tab and no button', (
      tester,
    ) async {
      final api = await pumpSeller(tester, SellerWorkTab(onNavigate: (_) {}));
      expect(byKey('tab-jobs'), findsNothing);
      expect(byKey('tab-finished'), findsNothing);
      expect(byKey('product-listing-1'), findsOneWidget);
      await press(tester, 'tab-requests');
      // The sample asked for with the product is on the same card.
      expect(byKey('request-app-1'), findsOneWidget);
      expect(byKey('sample-sample-1'), findsNothing);
      api.onJson(
        'POST',
        '/market/applications/app-1/approve',
        <String, dynamic>{'contract_id': 'c1'},
      );
      await tester.tap(
        find.descendant(
          of: byKey('request-app-1'),
          matching: find.text(_w('s.req.yes')),
        ),
      );
      await rest(tester);
      expect(
        api.to('POST', '/market/applications/app-1/approve'),
        hasLength(1),
      );
      await leave(tester);
    });

    testWidgets('the shop decides who brought an order', (tester) async {
      final api = await pumpSeller(
        tester,
        SellerWorkTab(onNavigate: (_) {}),
        routes: (api) => api.onJson(
          'POST',
          '/market/attribution-claims/claim-1/decide',
          <String, dynamic>{'id': 'claim-1', 'state': 'APPROVED'},
        ),
      );
      await press(tester, 'tab-requests');
      await bring(tester, 'claims');
      await tester.tap(
        find
            .descendant(
              of: byKey('claims'),
              matching: find.bySubtype<ButtonStyleButton>(),
            )
            .last,
      );
      await rest(tester);
      expect(
        api.to('POST', '/market/attribution-claims/claim-1/decide'),
        hasLength(1),
      );
      await leave(tester);
    });

    testWidgets('a draft: a note goes along with the request', (tester) async {
      final api = await pumpSeller(
        tester,
        const ReviewScreen(hireId: 'hire-1'),
        jobs: true,
        routes: (api) {
          _draft(api);
          api.onJson(
            'POST',
            '/hires/hire-1/drafts/d1/request-revision',
            hireJson('hire-1', 'REVISION_REQUESTED'),
          );
        },
      );
      await press(tester, 'ask-changes');
      await bring(tester, 'review-words');
      await tester.enterText(
        find.descendant(
          of: byKey('review-words'),
          matching: find.byType(TextField),
        ),
        'Say the price louder',
      );
      await rest(tester);
      await press(tester, 'send-changes');
      expect(
        api
            .to('POST', '/hires/hire-1/drafts/d1/request-revision')
            .single
            .jsonBody,
        <String, dynamic>{
          'note': '0:12 Show the border longer\nSay the price louder',
        },
      );
      expect(byKey('review-asked'), findsOneWidget);
      await leave(tester);
    });
  });

  testWidgets('a product goes out from one page: a new one from the list', (
    tester,
  ) async {
    final api = await pumpSeller(
      tester,
      const PostProductScreen(),
      routes: (api) => api
        ..onJson(
          'POST',
          '/market/listings/from-product',
          productRow('new', 'DRAFT'),
        )
        ..onJson('PATCH', '/market/listings/new', productRow('new', 'DRAFT'))
        ..onJson('PUT', '/market/listings/new/terms', <String, dynamic>{
          'ok': true,
        })
        ..onJson(
          'POST',
          '/market/listings/new/publish',
          productRow('new', 'ACTIVE'),
        ),
    );
    // Without a product it says what is missing, in its own part.
    await press(tester, 'post-go');
    expect(byKey('post-problem'), findsOneWidget);
    expect(api.requests.where((r) => r.method != 'GET'), isEmpty);
    await press(tester, 'product-pick');
    await press(tester, 'product-p1');
    expect(byKey('post-picked'), findsOneWidget);
    await bring(tester, 'order-money');
    expect(byKey('rate-advice'), findsOneWidget);
    expectNoOverflow(tester);
    await press(tester, 'post-go');
    expect(
      api.requests.where((r) => r.method != 'GET').map((r) => r.path).last,
      endsWith('/publish'),
    );
    await leave(tester);
  });

  testWidgets('a switch of the notices saves at once, and goes back when the '
      'server refuses', (tester) async {
    var refuse = false;
    final api = await pumpSeller(
      tester,
      const SellerSettingsPage(),
      routes: (api) => api.on(
        'PATCH',
        '/account/notification-preferences',
        (r) => refuse
            ? const FakeReply(<String, dynamic>{
                'code': 'NOT_FOUND',
                'message_en': 'Not saved',
                'message_bn': 'সেভ হয়নি',
                'retryable': false,
              }, statusCode: 404)
            : FakeReply(<String, dynamic>{
                'push_enabled': true,
                'sms_enabled': false,
                'muted_categories': <String>['MONEY'],
                'categories': <String>['MONEY', 'RECONCILIATION'],
                'push_transport_available': true,
                'sms_transport_available': false,
                ...r.jsonBody,
              }),
      ),
    );
    await bring(tester, 'set-cat-MONEY');
    bool on(String key) => tester
        .widget<Switch>(
          find.descendant(of: byKey(key), matching: find.byType(Switch)),
        )
        .value;
    expect(on('set-cat-MONEY'), isTrue);
    await tester.tap(
      find.descendant(
        of: byKey('set-cat-MONEY'),
        matching: find.byType(Switch),
      ),
    );
    await rest(tester);
    final sent = api.requests.where((r) => r.method != 'GET').single;
    expect(sent.jsonBody['muted_categories'], <String>['MONEY']);
    expect(on('set-cat-MONEY'), isFalse);
    refuse = true;
    await tester.tap(
      find.descendant(
        of: byKey('set-cat-MONEY'),
        matching: find.byType(Switch),
      ),
    );
    await rest(tester);
    expect(on('set-cat-MONEY'), isFalse);
    await leave(tester);
  });

  testWidgets('sales: a new shop gets words, not an empty chart', (
    tester,
  ) async {
    await pumpSeller(
      tester,
      const SellerAnalyticsPage(),
      routes: (api) => api.onJson(
        'GET',
        '/market/seller/analytics',
        reportJson(empty: true),
      ),
    );
    expect(byKey('analytics-empty'), findsOneWidget);
    expect(byKey('analytics-funnel'), findsNothing);
    await leave(tester);
  });

  testWidgets('a chat: the short answer fills the box, and sends nothing', (
    tester,
  ) async {
    final api = await pumpSeller(
      tester,
      const ChatScreen(threadId: 'thread-1'),
      jobs: true,
      routes: (api) => api.onJson(
        'POST',
        '/market/threads/thread-1/messages',
        <String, dynamic>{'id': 'm9'},
      ),
    );
    final first = _w('s.msg.q.making1');
    await tester.tap(find.text(first));
    await rest(tester);
    expect(
      tester
          .widget<TextField>(
            find.descendant(
              of: byKey('chat-box'),
              matching: find.byType(TextField),
              matchRoot: true,
            ),
          )
          .controller!
          .text,
      first,
    );
    expect(api.requests.where((r) => r.method == 'POST'), isEmpty);
    await press(tester, 'chat-send');
    expect(
      api.to('POST', '/market/threads/thread-1/messages').single.jsonBody,
      containsPair('body', first),
    );
    await leave(tester);
  });

  testWidgets('the doors of the shop page', (tester) async {
    await pumpSeller(tester, const ShopScreen());
    await bring(tester, 'door-plan');
    await _opens(tester, 'door-plan', find.byType(PlansPage));
    await bring(tester, 'door-settings');
    await _opens(tester, 'door-settings', find.byType(SellerSettingsPage));
    await leave(tester);
  });
}

/// A draft that waits for the shop, with one note in it.
void _draft(FakeApiAdapter api) => api.onJson(
  'GET',
  '/hires/hire-1',
  hireJson(
    'hire-1',
    'DRAFT_SUBMITTED',
    more: <String, dynamic>{
      'kill_fee_bps': 3000,
      'kill_fee_paisa': 216000,
      'review_due_at': ahead(const Duration(hours: 30)),
      'deliverable': <String, dynamic>{
        'id': 'd1',
        'state': 'IN_REVIEW',
        'draft_url': 'https://youtu.be/abcdefghijk',
        'draft_note': 'First cut',
        'draft_images': <J>[],
        'revision_count': 0,
        'revisions_left': 2,
        'draft_submitted_at': ago(const Duration(hours: 5)),
        'review_due_at': ahead(const Duration(hours: 30)),
        'notes': <J>[
          <String, dynamic>{
            'id': 'n1',
            'round': 1,
            'at_seconds': 12,
            'body': 'Show the border longer',
            'side': 'SELLER',
            'created_at': ago(const Duration(hours: 1)),
          },
        ],
      },
    },
  ),
);
