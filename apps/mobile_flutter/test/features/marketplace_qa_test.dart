import 'package:ecomsbd/data/chat_orders/chat_orders.dart';
import 'package:ecomsbd/data/market/market_v2.dart';
import 'package:ecomsbd/features/orders/order_compose_screen.dart';
import 'package:ecomsbd/features/seller/creator_screen.dart';
import 'package:ecomsbd/features/seller/creators_tab.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/chat_order_strings.dart';
import 'package:ecomsbd/l10n/market_v2_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'commerce_harness.dart';
import 'market_v2_harness.dart';
import 'seller_final_harness.dart';

/// The phone's side of the marketplace QA list: the money of a pasted order (QA-13), a
/// format nobody makes (QA-09), one shortlist at a time (QA-10), test profiles (QA-11).

Map<String, dynamic> _list(String id, String name, String? note) =>
    <String, dynamic>{
      'id': id,
      'name': name,
      'items': <J>[
        <String, dynamic>{
          'id': 'row-$id',
          'note': note,
          'creator': exploreCreator('rimalooks', 'Rima Looks'),
        },
      ],
    };

void _lists(FakeApiAdapter api, List<J> lists) {
  api.onJson('GET', '/shortlists', <String, dynamic>{'items': lists});
  for (final list in lists) {
    api
      ..onJson(
        'DELETE',
        '/shortlists/${list['id']}/items/row-${list['id']}',
        <String, dynamic>{},
      )
      ..onJson('POST', '/shortlists/${list['id']}/items', <String, dynamic>{});
  }
}

void main() {
  testWidgets('QA-13: the written delivery charge is the delivery field', (
    tester,
  ) async {
    const separate =
        'Delivery charge is written separately — check that the COD includes it';
    final harness = CommerceHarness()
      ..adapter.onJson('POST', '/orders/parse', <String, dynamic>{
        'customer_name': 'Nusrat Jahan',
        'phones': <String>['01712345678'],
        'selected_phone': '01712345678',
        'address': 'House 4, Road 2, Dhanmondi',
        'items': <dynamic>[
          <String, dynamic>{
            'name': 'Panjabi',
            'quantity': 2,
            'unit_price_paisa': 250000,
          },
        ],
        'cod_amount_paisa': 510000,
        'delivery_fee_paisa': 10000,
        'confidence': <String, dynamic>{'amount': 1.0},
        'warnings': <String>[separate],
        'needs_phone_selection': false,
        'is_low_confidence': false,
        'source_text': 'raw',
      });
    await pumpCommerceScreen(
      tester,
      const OrderComposeScreen(startWithPaste: true),
      harness: harness,
      size: const Size(420, 2600),
    );
    await tester.enterText(find.byType(TextFormField).first, 'raw');
    await tester.tap(find.text('Read the message'));
    await settle(tester);
    // The price and the charge, each in its own field; they add up to the written COD.
    for (final text in <String>['Panjabi', '2500', '100']) {
      expect(
        find.widgetWithText(TextField, text),
        findsOneWidget,
        reason: text,
      );
    }
    expect(find.text('৳5,100'), findsWidgets);
    expect(find.text(chatOrderEn['pd.w.deliverySeparate']!), findsOneWidget);
    expect(find.text(separate), findsNothing);
  });

  test('QA-13: the price agreed in the chat wins over the catalogue', () {
    Map<String, dynamic> item(int? written) => <String, dynamic>{
      'name': 'panjabi',
      'quantity': 2,
      'unit_price_paisa': ?written,
      'match': <String, dynamic>{
        'status': 'MATCHED',
        'product_name': 'Black Panjabi',
        'unit_price_paisa': 92500,
      },
    };
    expect(ChatDraftItem.fromJson(item(80000)).unitPricePaisa, 80000);
    expect(ChatDraftItem.fromJson(item(null)).unitPricePaisa, 92500);
  });

  test('QA-13: every parser sentence has words in both languages', () {
    expect(
      parseNoteKey('2 phone numbers found — choose the delivery number'),
      'pd.w.severalPhones',
    );
    expect(parseNoteKey('No delivery address recognised'), 'pd.w.noAddress');
    expect(parseNoteKey('Something new'), isNull);
    final keys = chatOrderEn.keys.where((key) => key.startsWith('pd.w.'));
    expect(keys, hasLength(12));
    for (final key in keys) {
      expect(chatOrderBn[key], matches(RegExp('[ঀ-৿]')), reason: key);
    }
  });

  group('QA-09', () {
    CompareCard card(String handle, Map<String, int> totals, {J? pack}) =>
        CompareCard(<String, dynamic>{
          'handle': handle,
          'stats': const <J>[],
          'deals': <String, dynamic>{
            for (final MapEntry(:key, :value) in totals.entries)
              key: <String, dynamic>{'total_paisa': value},
          },
          'packages': <J>[?pack],
        });

    test('the price row stays, and one price alone is not the best', () {
      final reel = card('a', <String, int>{'SHORT_VIDEO': 500});
      final full = card('b', <String, int>{'DEDICATED_VIDEO': 900});
      final free = card('c', <String, int>{'DEDICATED_VIDEO': 0});
      CompareRow price(List<CompareCard> cards) => compareRows(
        cards,
        'DEDICATED_VIDEO',
      ).singleWhere((row) => row.key == CompareKey.price);
      expect(price(<CompareCard>[reel, reel]).values, <int?>[null, null]);
      expect(price(<CompareCard>[reel, reel]).best, <bool>[false, false]);
      expect(price(<CompareCard>[reel, full]).best, <bool>[false, false]);
      expect(price(<CompareCard>[full, free]).values, <int?>[900, 0]);
      expect(price(<CompareCard>[full, free]).best, <bool>[false, true]);
    });

    test('a rate by views is an offer without a total', () {
      final views = card(
        'v',
        const <String, int>{},
        pack: <String, dynamic>{
          'id': 'p1',
          'format': 'DEDICATED_VIDEO',
          'terms': <String, dynamic>{
            'model': 'CPM',
            'rate_per_1000_paisa': 5000,
            'cap_paisa': 300000,
          },
        },
      );
      expect(views.rateOf('DEDICATED_VIDEO')?.paisa, 5000);
      expect(views.rateOf('SHORT_VIDEO'), isNull);
      expect(compareFormats(<CompareCard>[views], 'PHOTO_POST'), <String>[
        ...tileFormats,
        'PHOTO_POST',
      ]);
    });

    for (final locale in AppLocale.values) {
      testWidgets('another format is picked in the table (${locale.name})', (
        tester,
      ) async {
        final words = locale == AppLocale.bn ? marketV2Bn : marketV2En;
        await pumpSeller(
          tester,
          const SellerCreatorsTab(),
          locale: locale,
          jobs: true,
        );
        await press(tester, 'goal-SHORT_VIDEO');
        for (final handle in <String>['rimalooks', 'taniacooks']) {
          await bring(tester, 'creator-$handle');
          final check = find.descendant(
            of: byKey('creator-$handle'),
            matching: find.text(words['mv.x.compare']!),
          );
          await tester.ensureVisible(check);
          await settle(tester);
          await tester.tap(check);
          await rest(tester);
        }
        await tester.tap(byKey('compare-open'));
        await rest(tester);
        expect(find.text(words['mv.notOffered']!), findsNothing);
        await tester.tap(byKey('compare-format'));
        await rest(tester);
        await tester.tap(find.text(words['mv.fmt.DEDICATED_VIDEO']!).last);
        await rest(tester);
        expect(find.text(words['mv.x.row.price']!), findsOneWidget);
        expect(find.text(words['mv.notOffered']!), findsNWidgets(2));
        expect(byKey('compare-nobody'), findsOneWidget);
        expectNoOverflow(tester);
        await leave(tester);
      });
    }
  });

  group('QA-10', () {
    testWidgets('in one list: only that row goes, and Undo keeps the note', (
      tester,
    ) async {
      final api = await pumpSeller(
        tester,
        const SellerCreatorsTab(),
        routes: (api) => _lists(api, <J>[_list('A', 'Eid', 'for Eid')]),
      );
      await press(tester, 'tab-new');
      await bring(tester, 'save-rimalooks');
      await press(tester, 'save-rimalooks');
      expect(api.to('DELETE', '/shortlists/A/items/row-A'), hasLength(1));
      await tester.tap(find.text(marketV2En['mv.l.undo']!));
      await rest(tester);
      expect(
        api.to('POST', '/shortlists/A/items').single.jsonBody,
        <String, dynamic>{'handle': 'rimalooks', 'note': 'for Eid'},
      );
      await leave(tester);
    });

    testWidgets('in two lists: the shop says which; closing changes nothing', (
      tester,
    ) async {
      final api = await pumpSeller(
        tester,
        const SellerCreatorsTab(),
        routes: (api) => _lists(api, <J>[
          _list('A', 'Eid', 'for Eid'),
          _list('B', 'Winter', 'ask about Reels'),
        ]),
      );
      await press(tester, 'tab-new');
      await bring(tester, 'save-rimalooks');
      await press(tester, 'save-rimalooks');
      expect(byKey('which-shortlist'), findsOneWidget);
      Navigator.of(tester.element(byKey('which-shortlist'))).pop();
      await rest(tester);
      expect(api.requests.where((r) => r.method == 'DELETE'), isEmpty);

      await press(tester, 'save-rimalooks');
      await press(tester, 'from-A');
      expect(
        api.requests.where((r) => r.method == 'DELETE').map((r) => r.path),
        <Matcher>[endsWith('/shortlists/A/items/row-A')],
      );
      await leave(tester);
    });
  });

  for (final locale in AppLocale.values) {
    for (final open in <bool>[true, false]) {
      testWidgets('QA-11: public page $open (${locale.name})', (tester) async {
        final words = locale == AppLocale.bn ? marketV2Bn : marketV2En;
        await pumpV2(
          tester,
          const CreatorScreen(handle: 'mimdrapes'),
          locale: locale,
          routes: (api) => api.onJson(
            'GET',
            '/network/creators/mimdrapes',
            <String, dynamic>{...creatorPageJson(), 'public_page': open},
          ),
        );
        await rest(tester);
        expect(byKey('profile-share'), open ? findsOneWidget : findsNothing);
        if (!open) {
          // Under the name; the block about the creator says it again.
          await bring(tester, 'private-page');
          expect(find.text(words['mv.p.private']!), findsWidgets);
          await bring(tester, 'private-profile');
          expect(find.text(words['mv.p.public']!), findsNothing);
        }
        await leave(tester);
      });
    }
  }
}
