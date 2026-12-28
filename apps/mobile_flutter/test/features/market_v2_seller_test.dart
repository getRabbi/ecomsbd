import 'dart:convert';
import 'dart:typed_data';

import 'package:ecomsbd/core/photo.dart';
import 'package:ecomsbd/features/market_deals/deal_inbox.dart';
import 'package:ecomsbd/features/market_v2/creator_profile_screen.dart';
import 'package:ecomsbd/features/market_v2/creators_page.dart';
import 'package:ecomsbd/features/market_v2/today.dart';
import 'package:ecomsbd/features/network/seller_phone_home.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/market_v2_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'commerce_harness.dart';
import 'market_v2_harness.dart';

/// The seller's screens of Marketplace V2 at 360 × 800, in English and Bangla and with the
/// largest text the app allows.

/// One dot of a picture: the photo picker's answer.
final Uint8List _dot = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
);

List<Override> _photo() => <Override>[
  photoPickerProvider.overrideWithValue(() async => _dot),
  photoMakerProvider.overrideWithValue((bytes) async => bytes),
];

const List<String> _home = <String>[
  'today-rail',
  'match-deck',
  'home-today',
  'home-creators',
  'home-overview',
  'sold-videos',
  'budget-finder',
  'home-listings',
  'home-more',
  'home-invite-card',
];

void main() {
  for (final locale in AppLocale.values) {
    final words = locale == AppLocale.bn ? marketV2Bn : marketV2En;
    for (final scale in <double>[1, 1.35]) {
      final name = '${locale.name}, text × $scale';

      testWidgets('Home: every block, in the order of the design ($name)', (
        tester,
      ) async {
        await pumpV2(
          tester,
          SellerPhoneHome(onNavigate: (_) {}),
          locale: locale,
          scale: scale,
        );
        await walk(tester, _home);
        await leave(tester);
      });

      testWidgets('Creators: the feed, the tiles and the niches fit ($name)', (
        tester,
      ) async {
        await pumpV2(tester, const CreatorsV2(), locale: locale, scale: scale);
        await walk(tester, <String>['today-rail', 'format-tiles', 'niche-all']);
        await leave(tester);
      });

      testWidgets('a creator page fits, with the fee in the price ($name)', (
        tester,
      ) async {
        await pumpV2(
          tester,
          const CreatorProfileScreen(handle: 'mimdrapes'),
          locale: locale,
          scale: scale,
        );
        // 4,500 for the creator and the API's 10 %.
        expect(
          find.descendant(
            of: byKey('price-bar'),
            matching: find.textContaining(
              locale == AppLocale.bn ? '৪,৯৫০' : '4,950',
            ),
          ),
          findsOneWidget,
        );
        await walk(tester, <String>[
          'creator-rates',
          'hire-panel',
          'reviews-block',
          'also-look-at',
        ]);
        await leave(tester);
      });

      testWidgets('Today: viewer, report and the composer fit ($name)', (
        tester,
      ) async {
        final api = await pumpV2(
          tester,
          SellerPhoneHome(onNavigate: (_) {}),
          locale: locale,
          scale: scale,
          overrides: _photo(),
        );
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

      testWidgets('compare: two creators in one table ($name)', (tester) async {
        final api = await pumpV2(
          tester,
          const CreatorsV2(),
          locale: locale,
          scale: scale,
        );
        await press(tester, 'tab-search');
        for (final handle in <String>['rimalooks', 'taniacooks']) {
          await bring(tester, 'found-$handle');
          final check = find.descendant(
            of: byKey('found-$handle'),
            matching: find.text(words['mv.x.compare']!),
          );
          await tester.ensureVisible(check);
          await settle(tester);
          await tester.tap(check);
          await rest(tester);
        }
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

    testWidgets('a match: Skip, Save and Invite move on (${locale.name})', (
      tester,
    ) async {
      final api = await pumpV2(
        tester,
        SellerPhoneHome(onNavigate: (_) {}),
        locale: locale,
      );
      await bring(tester, 'match-nilasews');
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
  }

  for (final locale in AppLocale.values) {
    testWidgets('the feed: Why this?, Not interested, Undo (${locale.name})', (
      tester,
    ) async {
      final api = await pumpV2(tester, const CreatorsV2(), locale: locale);
      Finder on(String key) =>
          find.descendant(of: byKey('sreq-1:cr-1'), matching: byKey(key));
      Future<void> tap(Finder finder) async {
        await tester.ensureVisible(finder);
        await settle(tester, frames: 3);
        await tester.tap(finder);
        await rest(tester);
      }

      await bring(tester, 'creator-mimdrapes');
      // Seen: half of the card for a second.
      await tester.pump(const Duration(milliseconds: 1100));
      await tester.pump(const Duration(milliseconds: 1100));
      await tap(on('why-this'));
      expectNoOverflow(tester);
      await tap(on('not-interested'));
      expectNoOverflow(tester);
      await tap(byKey('hide-TOO_SMALL'));
      final hide = api.to('POST', '/discovery/seller/actions').last.jsonBody;
      expect(hide, containsPair('action', 'hide'));
      expect(hide, containsPair('reason', 'TOO_SMALL'));
      expect(hide, containsPair('request_id', 'sreq-1'));
      await tap(byKey('unhide'));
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

    for (final n in <int>[3, 0]) {
      testWidgets('$n reviews to write (${locale.name})', (tester) async {
        await pumpV2(
          tester,
          SellerPhoneHome(onNavigate: (_) {}),
          locale: locale,
          routes: (api) => api.onJson(
            'GET',
            '/market/reviews/count',
            <String, dynamic>{'pending': n},
          ),
        );
        await bring(tester, 'home-today');
        await rest(tester);
        expect(byKey('today-reviews'), n == 0 ? findsNothing : findsOneWidget);
        if (n > 0) {
          expect(
            find.textContaining(
              locale == AppLocale.bn ? '৩টি রিভিউ' : 'Reviews to write (3)',
            ),
            findsOneWidget,
          );
        }
        await leave(tester);
      });
    }
  }

  testWidgets('Home asks only for what the first screen shows', (tester) async {
    final api = await pumpV2(tester, SellerPhoneHome(onNavigate: (_) {}));
    expect(api.to('GET', '/market/today'), hasLength(1));
    for (final path in <String>[
      '/market/seller/overview',
      '/creators/budget',
      '/market/listings',
      '/creators/explore',
      '/analytics/today',
    ]) {
      expect(api.to('GET', path), isEmpty, reason: path);
    }
    await leave(tester);
  });

  testWidgets('a new shop sees no rows of zeros', (tester) async {
    await pumpV2(
      tester,
      SellerPhoneHome(onNavigate: (_) {}),
      routes: (api) => api
        ..onJson('GET', '/market/seller/counts', <String, dynamic>{
          for (final key in sellerCountsJson().keys) key: 0,
        })
        ..onJson('GET', '/market/today', <String, dynamic>{
          ...todayJson(seller: true),
          'cards': <J>[],
          'matches': null,
          'sold': <J>[],
        }),
    );
    await walk(tester, <String>[
      'today-rail',
      'home-creators',
      'budget-finder',
      'home-more',
      'home-invite-card',
    ]);
    expect(byKey('home-first-need'), findsNothing);
    await leave(tester);
  });

  testWidgets('an older API: its unknown blocks are left out, no error', (
    tester,
  ) async {
    await pumpV2(
      tester,
      SellerPhoneHome(onNavigate: (_) {}),
      routes: (api) {
        for (final path in <String>[
          '/market/today',
          '/market/seller/overview',
          '/creators/budget',
        ]) {
          api.on(
            'GET',
            path,
            (_) => const FakeReply(<String, dynamic>{
              'code': 'NOT_FOUND',
              'message_en': 'Not here',
              'message_bn': 'নেই',
              'retryable': false,
            }, statusCode: 404),
          );
        }
      },
    );
    final seen = await walk(tester, <String>[
      'home-today',
      'home-creators',
      'home-listings',
      'home-more',
      'home-invite-card',
    ]);
    expect(seen.where((text) => text.contains('Not here')), isEmpty);
    await leave(tester);
  });

  testWidgets('a shop that is not verified looks around, and gets no invite '
      'link or shop numbers', (tester) async {
    final api = await pumpV2(
      tester,
      SellerPhoneHome(onNavigate: (_) {}),
      profile: profileJson(
        network: 'NONE',
        permissions: <String>['market.manage'],
        features: <String, String>{
          'explore': 'OPEN',
          'deals': 'NEEDS_APPROVAL',
        },
      ),
    );
    await walk(tester, <String>[
      'today-rail',
      'match-deck',
      'home-creators',
      'sold-videos',
      'budget-finder',
      'home-more',
    ]);
    for (final path in <String>[
      '/market/seller/counts',
      '/discovery/seller/feed',
      '/market/seller/overview',
    ]) {
      expect(api.to('GET', path), isEmpty, reason: path);
    }
    await leave(tester);
  });

  testWidgets('the budget: the slider asks once it rests, the row opens the '
      'package', (tester) async {
    final api = await pumpV2(tester, SellerPhoneHome(onNavigate: (_) {}));
    await bring(tester, 'budget-slider');
    await rest(tester);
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
    // The price is the API's, fee included, not a sum made here.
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
    ('a new one about the only live listing', <String>['listing-1'], false),
    (
      'a new one about the listing the shop picks',
      <String>['listing-1', 'listing-7'],
      false,
    ),
    ('no chat without a live listing', <String>[], false),
  ]) {
    testWidgets('Message on a creator page: $title', (tester) async {
      final api = await pumpV2(
        tester,
        const CreatorProfileScreen(handle: 'mimdrapes'),
        routes: (api) => api
          ..onJson('GET', '/market/threads', <String, dynamic>{
            'items': <J>[
              for (final handle in <String>[
                'someoneelse',
                if (chats) 'mimdrapes',
              ])
                <String, dynamic>{
                  'id': 'thread-$handle',
                  'listing': <String, dynamic>{},
                  'counterpart': <String, dynamic>{'handle': handle},
                },
            ],
          })
          ..onJson('GET', '/market/listings', <String, dynamic>{
            'items': <J>[
              for (final id in live) listingRow(id, 'ACTIVE', 'Deal $id'),
            ],
          })
          ..onJson('POST', '/market/threads', <String, dynamic>{'id': 'new'}),
      );
      await press(tester, 'bar-message');
      if (live.length > 1) {
        expect(byKey('message-listing'), findsOneWidget);
        await press(tester, 'pick-listing-7');
      }
      final opened = <String>[
        for (final screen in tester.widgetList<ThreadScreen>(
          find.byType(ThreadScreen),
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

  testWidgets('the search: a save makes the first list, filters clear', (
    tester,
  ) async {
    final api = await pumpV2(tester, const CreatorsV2());
    await press(tester, 'tab-search');
    await bring(tester, 'save-rimalooks');
    await press(tester, 'save-rimalooks');
    expect(
      api.to('POST', '/shortlists').single.jsonBody,
      containsPair('handle', 'rimalooks'),
    );
    await tester.drag(byKey('creators-page'), const Offset(0, 4000));
    await rest(tester);
    api.onJson('GET', '/creators/explore', <String, dynamic>{
      'items': <J>[],
      'total': 0,
      'advanced_filters': true,
    });
    await bring(tester, 'explore-filters');
    await press(tester, 'explore-filters');
    expectNoOverflow(tester);
    // A Bangla keyboard types Bangla digits.
    await tester.enterText(byKey('filter-price'), '৫০০০');
    await press(tester, 'filter-apply');
    expect(
      api.to('GET', '/creators/explore').last.query['max_price_paisa'],
      500000,
    );
    await bring(tester, 'explore-none');
    await press(tester, 'explore-clear');
    await leave(tester);
  });

  testWidgets('hire is open: the price is the hire quote, never a sum', (
    tester,
  ) async {
    final api = await pumpV2(
      tester,
      const CreatorProfileScreen(handle: 'mimdrapes'),
      profile: profileJson(hire: true),
      routes: (api) => api
        ..onJson(
          'GET',
          '/network/creators/mimdrapes',
          creatorPageJson(hire: true),
        )
        ..on('POST', '/hires/quote', (r) {
          final rush = r.jsonBody['rush'] == true;
          return FakeReply(<String, dynamic>{
            'funding_paisa': rush ? 550000 : 450000,
            'fee_bps': 700,
            'fee_gross_paisa': 31500,
            'discount_paisa': 0,
            'total_paisa': rush ? 588500 : 481500,
          });
        }),
    );
    expect(find.textContaining('4,815'), findsWidgets);
    expect(api.to('GET', '/promotions/quote'), isEmpty);
    await bring(tester, 'rush');
    await press(tester, 'rush');
    expect(api.to('POST', '/hires/quote').last.jsonBody['rush'], isTrue);
    expect(find.textContaining('5,885'), findsWidgets);
    expect(byKey('profile-hire'), findsOneWidget);
    // The bar at the foot has one button: here it hires.
    expect(byKey('bar-invite-button'), findsNothing);
    await leave(tester);
  });

  testWidgets('the menu of a page marks the part being read', (tester) async {
    await pumpV2(tester, const CreatorProfileScreen(handle: 'mimdrapes'));
    bool on(String key) => tester
        .widgetList<Semantics>(
          find.descendant(of: byKey(key), matching: find.byType(Semantics)),
        )
        .any((s) => s.properties.selected ?? false);
    // By finger: "ensure visible" on a pinned header goes to the end of the page.
    await tester.drag(find.byType(CustomScrollView), const Offset(0, -320));
    await rest(tester);
    expect(on('go-channels'), isTrue);
    await tester.tap(byKey('go-rates'));
    await rest(tester);
    expect(on('go-rates'), isTrue);
    expect(on('go-channels'), isFalse);
    await bring(tester, 'reviews-block');
    await rest(tester);
    expect(on('go-reviews'), isTrue);
    await leave(tester);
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
