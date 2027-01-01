import 'dart:convert';
import 'dart:typed_data';

import 'package:ecomsbd/features/market_v2/today.dart';
import 'package:ecomsbd/features/seller/chats_screen.dart';
import 'package:ecomsbd/features/seller/creator_screen.dart';
import 'package:ecomsbd/features/seller/creators_tab.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/market_v2_strings.dart';
import 'package:ecomsbd/l10n/seller_final_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'commerce_harness.dart';
import 'market_v2_harness.dart';
import 'seller_final_harness.dart';

/// Find creators on the phone: the goal first, then who; the other ways to a creator; the
/// creator's page with its offer. At 360 × 800, in English and Bangla, also with the largest
/// text the app allows.

/// One dot of a picture: the photo picker's answer.
final Uint8List _dot = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
);

J _quote(RecordedRequest r) {
  final rush = r.jsonBody['rush'] == true;
  return <String, dynamic>{
    'funding_paisa': rush ? 550000 : 450000,
    'fee_bps': 700,
    'fee_gross_paisa': rush ? 38500 : 31500,
    'discount_paisa': 0,
    'fee_paisa': rush ? 38500 : 31500,
    'total_paisa': rush ? 588500 : 481500,
    'max_advance_paisa': rush ? 275000 : 225000,
    'protection': 'DIRECT_UNPROTECTED',
    'accept_hours': 48,
    'review_hours': 72,
  };
}

/// The creator takes paid jobs, and the server counts what one costs.
void _hires(FakeApiAdapter api) => api
  ..onJson('GET', '/network/creators/mimdrapes', creatorPageJson(hire: true))
  ..on('POST', '/hires/quote', (r) => FakeReply(_quote(r)));

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await settle(tester, frames: 3);
  await tester.tap(finder);
  await rest(tester);
}

/// "Everybody": the tab whose list is the search.
Future<void> _search(WidgetTester tester) => press(tester, 'tab-new');

/// Ticks "Compare" on the card of each.
Future<void> _pick(
  WidgetTester tester,
  List<String> handles,
  Map<String, String> words,
) async {
  for (final handle in handles) {
    await bring(tester, 'creator-$handle');
    await _tap(
      tester,
      find.descendant(
        of: byKey('creator-$handle'),
        matching: find.text(words['mv.x.compare']!),
      ),
    );
  }
}

void main() {
  for (final locale in AppLocale.values) {
    final bangla = locale == AppLocale.bn;
    final words = bangla ? marketV2Bn : marketV2En;
    for (final scale in <double>[1, 1.3]) {
      final how = '${locale.name}, text × $scale';

      testWidgets('selling on commission: the matches, then everybody else '
          '($how)', (tester) async {
        await pumpSeller(
          tester,
          const SellerCreatorsTab(),
          locale: locale,
          scale: scale,
        );
        // D9: paid jobs are off, so there is one goal.
        expect(byKey('goal-SHORT_VIDEO'), findsNothing);
        final texts = await walk(tester, <String>[
          'goal-sell',
          'find-words',
          'creator-mimdrapes',
          'creator-tanistyle',
          'creator-homewithlia',
          'creator-rimalooks',
          'more-ways',
        ]);
        // 12 % of 1,250 for each delivered order, the shop's own product.
        expect(texts, contains(bangla ? '৳১৫০' : '৳150'));
        await leave(tester);
      });

      testWidgets('a paid goal: what the shop pays in all, from the server '
          '($how)', (tester) async {
        final api = await pumpSeller(
          tester,
          const SellerCreatorsTab(),
          locale: locale,
          scale: scale,
          jobs: true,
        );
        await press(tester, 'goal-SHORT_VIDEO');
        expect(
          api.to('GET', '/creators/explore').last.query['format'],
          'SHORT_VIDEO',
        );
        final texts = await walk(tester, <String>[
          'goal-sell',
          'goal-SHORT_VIDEO',
          'find-words',
          'creator-rimalooks',
          'creator-taniacooks',
          'more-ways',
          'way-budget',
        ]);
        expect(api.to('GET', '/creators/totals'), isNotEmpty);
        expect(byKey('find-matched'), findsNothing);
        expect(texts.every((text) => !text.contains('৳4,500')), isTrue);
        await leave(tester);
      });

      testWidgets('the filters are a sheet with the number found ($how)', (
        tester,
      ) async {
        final api = await pumpSeller(
          tester,
          const SellerCreatorsTab(),
          locale: locale,
          scale: scale,
          jobs: true,
        );
        await press(tester, 'goal-SHORT_VIDEO');
        await press(tester, 'find-filters');
        expect(byKey('find-filter-sheet'), findsOneWidget);
        expectNoOverflow(tester);
        // A Bangla keyboard types Bangla digits.
        final price = find
            .descendant(
              of: byKey('find-filter-sheet'),
              matching: find.byType(TextField),
            )
            .last;
        await tester.ensureVisible(price);
        await tester.enterText(price, '৫০০০');
        await rest(tester);
        expectNoOverflow(tester);
        await press(tester, 'filters-show');
        expect(byKey('find-filter-sheet'), findsNothing);
        expect(
          api.to('GET', '/creators/explore').last.query['max_price_paisa'],
          500000,
        );
        await leave(tester);
      });

      testWidgets('a creator page: who, selling for the shop, reviews ($how)', (
        tester,
      ) async {
        await pumpSeller(
          tester,
          const CreatorScreen(handle: 'mimdrapes'),
          locale: locale,
          scale: scale,
        );
        // The sum at the foot is what one delivered order earns the creator.
        expect(
          tester.widget<Text>(byKey('offer-total')).data,
          bangla ? '৳১৫০' : '৳150',
        );
        await walk(tester, <String>[
          'creator-who',
          'sell-offer',
          'creator-channels',
          'reviews-block',
          'also-look-at',
        ]);
        await leave(tester);
      });

      testWidgets('a creator page: the paid offer with every sum ($how)', (
        tester,
      ) async {
        await pumpSeller(
          tester,
          const CreatorScreen(handle: 'mimdrapes', goal: 'SHORT_VIDEO'),
          locale: locale,
          scale: scale,
          jobs: true,
          routes: _hires,
        );
        expect(
          tester.widget<Text>(byKey('offer-total')).data,
          bangla ? '৳৪,৮১৫' : '৳4,815',
        );
        await walk(tester, <String>[
          'creator-who',
          'offer-packages',
          'offer-words',
          'offer-advance',
          'offer-sums',
          'offer-steps',
          'to-sell',
          'creator-channels',
          'reviews-block',
        ]);
        await leave(tester);
      });

      testWidgets('the other ways to a creator open and fit ($how)', (
        tester,
      ) async {
        await pumpSeller(
          tester,
          const SellerCreatorsTab(),
          locale: locale,
          scale: scale,
          jobs: true,
          routes: (api) =>
              api.onJson('GET', '/creators/spotlight', <String, dynamic>{
                'items': <J>[exploreCreator('rimalooks', 'Rima Looks')],
              }),
        );
        await press(tester, 'goal-SHORT_VIDEO');
        for (final (way, part) in <(String, String)>[
          ('budget', 'budget-finder'),
          ('matches', 'match-deck'),
          ('sold', 'sold-videos'),
          ('today', 'today-rail'),
        ]) {
          await bring(tester, 'way-$way');
          await press(tester, 'way-$way');
          expect(byKey(part), findsOneWidget, reason: way);
          expectNoOverflow(tester);
          Navigator.of(tester.element(byKey(part))).pop();
          await rest(tester);
        }
        await leave(tester);
      });

      testWidgets('Today: viewer, report and the composer fit ($how)', (
        tester,
      ) async {
        final api = await pumpSeller(
          tester,
          const SellerCreatorsTab(),
          locale: locale,
          scale: scale,
          overrides: photos(_dot),
        );
        await bring(tester, 'way-today');
        await press(tester, 'way-today');
        // Own card first: it says that it waits for a check.
        await press(tester, 'today-t-mine');
        expect(byKey('today-viewer'), findsOneWidget);
        expect(byKey('today-state'), findsOneWidget);
        expect(byKey('today-report'), findsNothing);
        expectNoOverflow(tester);
        await tester.tapAt(const Offset(330, 300));
        await rest(tester);
        expect(find.textContaining('Free today'), findsWidgets);
        await press(tester, 'today-report');
        expectNoOverflow(tester);
        await press(tester, 'report-FAKE');
        expect(
          api.to('POST', '/market/today/t-user/report').single.jsonBody,
          <String, dynamic>{'reason': 'FAKE'},
        );
        expect(byKey('today-viewer'), findsNothing);
        // A reported card is gone for this shop at once.
        expect(byKey('today-t-user'), findsNothing);

        await press(tester, 'today-add');
        expect(byKey('today-composer'), findsOneWidget);
        expectNoOverflow(tester);
        await press(tester, 'today-photo');
        await tester.enterText(byKey('today-line'), 'New saree in');
        await rest(tester);
        expectNoOverflow(tester);
        await press(tester, 'today-post');
        expect(api.to('POST', '/market/today'), hasLength(1));
        expect(byKey('today-composer'), findsNothing);
        expect(find.text(words['mv.today.held']!), findsWidgets);
        await leave(tester);
      });

      testWidgets('compare: two creators in one table ($how)', (tester) async {
        final api = await pumpSeller(
          tester,
          const SellerCreatorsTab(),
          locale: locale,
          scale: scale,
          jobs: true,
        );
        await press(tester, 'goal-SHORT_VIDEO');
        await _pick(tester, <String>['rimalooks', 'taniacooks'], words);
        expectNoOverflow(tester);
        await tester.tap(byKey('compare-open'));
        await rest(tester);
        expect(byKey('compare-table'), findsOneWidget);
        expectNoOverflow(tester);
        expect(
          api.to('GET', '/creators/compare').single.query['ids'],
          'rimalooks,taniacooks',
        );
        expect(find.text(words['mv.x.row.price']!), findsOneWidget);
        await leave(tester);
      });
    }

    testWidgets('a match: Skip and Invite move on (${locale.name})', (
      tester,
    ) async {
      final api = await pumpSeller(
        tester,
        const SellerCreatorsTab(),
        locale: locale,
      );
      await bring(tester, 'way-matches');
      await press(tester, 'way-matches');
      expect(byKey('match-nilasews'), findsOneWidget);
      await press(tester, 'match-skip');
      expect(byKey('match-joyadaily'), findsOneWidget);
      await press(tester, 'match-invite-button');
      // The deck got shorter; its end is still on the screen.
      expect(byKey('match-end'), findsOneWidget);
      final sent = <Map<String, dynamic>>[
        for (final r in api.to('POST', '/discovery/seller/actions')) r.jsonBody,
      ];
      expect(sent.map((body) => body['action']), <String>['hide', 'invite']);
      // A skip gives no reason: nobody is told, and nothing is made up.
      expect(sent.first.containsKey('reason'), isFalse);
      expect(sent.last, containsPair('listing_id', 'listing-1'));
      expect(sent.last, containsPair('surface', 'seller_matches'));
      await leave(tester);
    });

    testWidgets('the matches: Why this?, Not interested, Undo '
        '(${locale.name})', (tester) async {
      final api = await pumpSeller(
        tester,
        const SellerCreatorsTab(),
        locale: locale,
      );
      Finder on(String key) =>
          find.descendant(of: byKey('sreq-1:cr-1'), matching: byKey(key));
      await bring(tester, 'creator-mimdrapes');
      // Seen: half of the card for a second.
      await tester.pump(const Duration(milliseconds: 1100));
      await tester.pump(const Duration(milliseconds: 1100));
      await _tap(tester, on('why-this'));
      expectNoOverflow(tester);
      await _tap(tester, on('not-interested'));
      expectNoOverflow(tester);
      await _tap(tester, byKey('hide-TOO_SMALL'));
      final hide = api.to('POST', '/discovery/seller/actions').last.jsonBody;
      expect(hide, containsPair('action', 'hide'));
      expect(hide, containsPair('reason', 'TOO_SMALL'));
      expect(hide, containsPair('request_id', 'sreq-1'));
      await _tap(tester, byKey('unhide'));
      expect(
        api.to('POST', '/discovery/seller/actions').last.jsonBody,
        containsPair('action', 'unhide'),
      );
      await leave(tester);
      final seen = <Map<String, dynamic>>[
        for (final r in api.to('POST', '/discovery/seller/events'))
          for (final e in r.jsonBody['events'] as List<dynamic>)
            if ((e as Map<String, dynamic>)['type'] == 'impression' &&
                e['creator_tenant_id'] == 'cr-1')
              e,
      ];
      expect(seen, hasLength(1));
      expect(seen.single, containsPair('surface', 'seller_home'));
    });
  }

  testWidgets('a shop that is not verified looks around: no matches, no sums '
      'of its own', (tester) async {
    final api = await pumpV2(
      tester,
      const SellerCreatorsTab(),
      profile: profileJson(
        network: 'NONE',
        permissions: <String>['market.manage'],
        features: <String, String>{
          'explore': 'OPEN',
          'deals': 'NEEDS_APPROVAL',
        },
      ),
      routes: serveSeller,
    );
    await walk(tester, <String>[
      'goal-sell',
      'creator-rimalooks',
      'more-ways',
      'way-today',
    ]);
    expect(byKey('way-matches'), findsNothing);
    for (final path in <String>[
      '/discovery/seller/feed',
      '/market/listings',
      '/creators/totals',
    ]) {
      expect(api.to('GET', path), isEmpty, reason: path);
    }
    await leave(tester);
  });

  testWidgets('the budget: the slider asks once it rests, the price is the '
      "server's", (tester) async {
    final api = await pumpSeller(tester, const SellerCreatorsTab(), jobs: true);
    await press(tester, 'goal-SHORT_VIDEO');
    await bring(tester, 'way-budget');
    await press(tester, 'way-budget');
    expect(
      api.to('GET', '/creators/budget').single.query['amount_paisa'],
      800000,
    );
    final slider = tester.widget<Slider>(byKey('budget-slider'));
    slider.onChanged!(12000);
    await tester.pump(const Duration(milliseconds: 100));
    slider.onChanged!(12500);
    await tester.pump(const Duration(milliseconds: 100));
    expect(api.to('GET', '/creators/budget'), hasLength(1));
    await rest(tester);
    expect(
      api.to('GET', '/creators/budget').last.query['amount_paisa'],
      1250000,
    );
    expect(api.to('GET', '/creators/budget'), hasLength(2));
    // The fee is in it, and it is not a sum made here.
    expect(
      find.descendant(
        of: byKey('budget-taniacooks'),
        matching: find.textContaining('4,180'),
      ),
      findsOneWidget,
    );
    await leave(tester);
  });

  for (final (title, live, chats) in <(String, List<String>, bool)>[
    ('the chat they have', <String>['listing-1'], true),
    ('a new one about the only live product', <String>['listing-1'], false),
    (
      'a new one about the product the shop picks',
      <String>['listing-1', 'listing-7'],
      false,
    ),
    ('no chat without a live product', <String>[], false),
  ]) {
    testWidgets('Message on a creator page: $title', (tester) async {
      final api = await pumpSeller(
        tester,
        const CreatorScreen(handle: 'mimdrapes'),
        routes: (api) => api
          ..onJson('GET', '/market/threads', <String, dynamic>{
            'items': <J>[
              for (final handle in <String>[
                'someoneelse',
                if (chats) 'mimdrapes',
              ])
                threadJson('thread-$handle', handle, 'Mim Drapes'),
            ],
          })
          ..onJson('GET', '/market/listings', <String, dynamic>{
            'items': <J>[
              for (final id in live) listingRow(id, 'ACTIVE', 'Deal $id'),
            ],
          })
          ..onJson('POST', '/market/threads', <String, dynamic>{'id': 'new'}),
      );
      await press(tester, 'profile-message');
      if (live.length > 1) {
        expect(byKey('message-listing'), findsOneWidget);
        await press(tester, 'pick-listing-7');
      }
      final opened = <String>[
        for (final screen in tester.widgetList<ChatScreen>(
          find.byType(ChatScreen),
        ))
          screen.threadId,
      ];
      expect(opened, <String>[
        if (chats) 'thread-mimdrapes' else if (live.isNotEmpty) 'new',
      ]);
      expect(
        <J>[for (final r in api.to('POST', '/market/threads')) r.jsonBody],
        <J>[
          if (!chats && live.isNotEmpty)
            <String, dynamic>{
              'listing_id': live.last,
              'creator_handle': 'mimdrapes',
            },
        ],
      );
      if (live.isEmpty) {
        expect(find.text(marketV2En['mv.x.post']!), findsOneWidget);
      }
      await leave(tester);
    });
  }

  testWidgets('the search: a save makes the first list; nobody found clears', (
    tester,
  ) async {
    final api = await pumpSeller(tester, const SellerCreatorsTab());
    await _search(tester);
    await bring(tester, 'save-rimalooks');
    await press(tester, 'save-rimalooks');
    expect(
      api.to('POST', '/shortlists').single.jsonBody,
      containsPair('handle', 'rimalooks'),
    );
    api.onJson('GET', '/creators/explore', <String, dynamic>{
      'items': <J>[],
      'total': 0,
      'advanced_filters': true,
    });
    await tester.drag(byKey('seller-creators'), const Offset(0, 6000));
    await rest(tester);
    await tester.enterText(byKey('find-words'), 'nobody');
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await rest(tester);
    expect(api.to('GET', '/creators/explore').last.query['q'], 'nobody');
    expect(byKey('find-none'), findsOneWidget);
    await leave(tester);
  });

  group('the paid offer', () {
    Future<FakeApiAdapter> open(
      WidgetTester tester, {
      void Function(FakeApiAdapter api)? routes,
    }) => pumpSeller(
      tester,
      const CreatorScreen(handle: 'mimdrapes', goal: 'SHORT_VIDEO'),
      jobs: true,
      routes: (api) {
        _hires(api);
        routes?.call(api);
      },
    );

    testWidgets('D11: what is sent is what was shown, after the tick', (
      tester,
    ) async {
      final api = await open(
        tester,
        routes: (api) => api.onJson(
          'POST',
          '/hires',
          hireJson(
            'hire-9',
            'OFFERED',
            more: <String, dynamic>{
              'respond_by': ahead(const Duration(hours: 48)),
            },
          ),
        ),
      );
      await bring(tester, 'offer-rush');
      await press(tester, 'offer-rush');
      expect(api.to('POST', '/hires/quote').last.jsonBody['rush'], isTrue);
      expect(tester.widget<Text>(byKey('offer-total')).data, '৳5,885');
      // Paid directly: nothing goes before the shop has ticked that.
      await press(tester, 'send-offer');
      expect(api.to('POST', '/hires'), isEmpty);
      expect(find.text(sellerFinalEn['s.offer.needConsent']!), findsOneWidget);
      await _tap(tester, find.text(sellerFinalEn['s.offer.consent']!));
      await press(tester, 'send-offer');
      final sent = api.to('POST', '/hires').single.jsonBody;
      expect(sent, containsPair('creator_handle', 'mimdrapes'));
      expect(sent, containsPair('package_id', 'p-reel'));
      expect(sent, containsPair('rush', true));
      expect(sent, containsPair('total_paisa', 588500));
      expect(sent, containsPair('accept_unprotected', true));
      expect(byKey('offer-sent'), findsOneWidget);
      await leave(tester);
    });

    testWidgets('the price changed meanwhile: the new one is shown, nothing is '
        'sent', (tester) async {
      final api = await open(
        tester,
        routes: (api) => api.on(
          'POST',
          '/hires',
          (_) => const FakeReply(<String, dynamic>{
            'code': 'CONFLICT',
            'message_en': 'Changed',
            'message_bn': 'বদলেছে',
            'retryable': false,
            'details': <String, dynamic>{'reason': 'quote_changed'},
          }, statusCode: 409),
        ),
      );
      await bring(tester, 'offer-sums');
      await _tap(tester, find.text(sellerFinalEn['s.offer.consent']!));
      api.on(
        'POST',
        '/hires/quote',
        (r) =>
            FakeReply(<String, dynamic>{..._quote(r), 'total_paisa': 517500}),
      );
      await press(tester, 'send-offer');
      expect(byKey('offer-sent'), findsNothing);
      expect(tester.widget<Text>(byKey('offer-total')).data, '৳5,175');
      await bring(tester, 'quote-changed');
      await leave(tester);
    });

    testWidgets('D9: a creator who takes no jobs, or a shop without them: '
        'only selling on commission', (tester) async {
      for (final jobs in <bool>[true, false]) {
        final api = await pumpSeller(
          tester,
          const CreatorScreen(handle: 'mimdrapes', goal: 'SHORT_VIDEO'),
          jobs: jobs,
          routes: jobs ? null : _hires,
        );
        expect(byKey('sell-offer'), findsOneWidget);
        expect(byKey('offer-packages'), findsNothing);
        expect(byKey('to-hire'), findsNothing);
        expect(api.to('POST', '/hires/quote'), isEmpty);
        await leave(tester);
      }
    });
  });

  testWidgets('the composer without a photo cannot post; three cards are the '
      'most', (tester) async {
    await pumpV2(
      tester,
      SingleChildScrollView(
        child: TodayComposer(
          kinds: const <String>['NEW_PRODUCT'],
          live: 0,
          max: 3,
          attachOptions: () async => const <AttachOption>[],
        ),
      ),
    );
    await tester.enterText(byKey('today-line'), 'New saree in');
    await rest(tester);
    expect(
      find.descendant(
        of: byKey('today-post'),
        matching: find.byWidgetPredicate(
          (w) => w is ButtonStyleButton && w.onPressed != null,
        ),
      ),
      findsNothing,
    );
    await pumpV2(
      tester,
      TodayComposer(
        kinds: const <String>['NEW_PRODUCT'],
        live: 3,
        max: 3,
        attachOptions: () async => const <AttachOption>[],
      ),
    );
    expect(byKey('today-full'), findsOneWidget);
    await leave(tester);
  });
}
