import 'dart:convert';
import 'dart:io';

import 'package:ecomsbd/app/providers.dart';
import 'package:ecomsbd/data/auth/auth_controller.dart';
import 'package:ecomsbd/data/auth/auth_models.dart';
import 'package:ecomsbd/data/market/deals.dart';
import 'package:ecomsbd/data/market/discovery.dart';
import 'package:ecomsbd/data/market/market.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/creator_studio/discovery_feed.dart';
import 'package:ecomsbd/features/creator_studio/studio_deals.dart';
import 'package:ecomsbd/features/market_seller/discover_creators.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/analytics_strings.dart';
import 'package:ecomsbd/l10n/discovery_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../data/auth_harness.dart';
import '../helpers.dart';
import 'commerce_harness.dart';

/// V5 Phase M5 on the phone (WP-M5.8):
///
/// * the Studio feed: tabs, reason chips, a card seen for a second counted
///   once, "Not for me" with a reason, search sent as words to the search and
///   only as a hash to the signals;
/// * the deal page: the feed position goes with take, follow the seller,
///   similar deals;
/// * the seller's Discover creators: one invite, "Invite top 10" and the plan
///   notice for a Free shop;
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
      'permissions': const <String>['market.view', 'market.manage'],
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
  String kind = 'CREATOR',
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
        marketRepositoryProvider.overrideWithValue(
          MarketRepository(auth.repository.api),
        ),
        dealsRepositoryProvider.overrideWithValue(
          DealsRepository(auth.repository.api),
        ),
        discoveryRepositoryProvider.overrideWithValue(
          DiscoveryRepository(auth.repository.api),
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

/// Leave the screen (its events flush) and let the requests land.
Future<void> _leave(WidgetTester tester) async {
  await tester.pumpWidget(const SizedBox.shrink());
  await settle(tester, frames: 4, step: const Duration(milliseconds: 50));
}

String _tr(AppLocale locale, String key) =>
    (locale == AppLocale.bn ? discoveryBn : discoveryEn)[key]!;

Map<String, dynamic> _item({
  String id = 'listing-1',
  String title = 'Cotton Panjabi for Eid with a long descriptive title',
  int position = 1,
}) => <String, dynamic>{
  'id': id,
  'slug': '$id-abc123',
  'title_en': title,
  'title_bn': null,
  'seller_name': 'Noor Fashion',
  'display_price_paisa': 100000,
  'per_delivered_paisa': 10000,
  'deal_mode': 'OPEN',
  'my_contract_status': null,
  'category': 'mens-fashion',
  'position': position,
  'source': 'ranked',
  'explore': false,
  'saved': false,
  'reason_chips': <Map<String, dynamic>>[
    <String, dynamic>{
      'code': 'NICHE',
      'en': 'Matches your niche',
      'bn': 'আপনার নিশের সাথে মেলে',
    },
  ],
};

Map<String, dynamic> _page(
  String surface,
  List<Map<String, dynamic>> items, {
  String requestId = 'req-1',
}) => <String, dynamic>{
  'request_id': requestId,
  'surface': surface,
  'items': items,
  'next_cursor': null,
};

List<Map<String, dynamic>> _events(AuthHarness auth) => <Map<String, dynamic>>[
  for (final request in auth.adapter.to('POST', '/discovery/events'))
    for (final event in request.jsonBody['events'] as List<dynamic>)
      event as Map<String, dynamic>,
];

void main() {
  test('the phone counts and hashes the way the web does', () {
    // The web's queryHash gives the same values (apps/web/lib/discovery.ts).
    expect(queryHash('  Panjabi '), 'e3ea2e28');
    expect(queryHash('panjabi'), 'e3ea2e28');
    expect(queryHash('পাঞ্জাবি'), 'da8500e3');
    final ledger = ImpressionLedger();
    expect(ledger.seen('r1', 'l1'), isTrue);
    expect(ledger.seen('r1', 'l1'), isFalse);
    expect(ledger.seen('r2', 'l1'), isTrue);
    final batch = EventBatch();
    for (var i = 0; i < eventBatchSize - 1; i += 1) {
      expect(batch.add(<String, dynamic>{'id': '$i'}), isNull);
    }
    expect(batch.add(<String, dynamic>{'id': 'last'}), hasLength(20));
    expect(batch.length, 0);
    expect(dwellBucket(const Duration(milliseconds: 500)), '0-2');
    expect(dwellBucket(const Duration(seconds: 3)), '2-5');
    expect(dwellBucket(const Duration(seconds: 10)), '5-15');
    expect(dwellBucket(const Duration(seconds: 30)), '15-60');
    expect(dwellBucket(const Duration(minutes: 2)), '60+');
    const viewport = Rect.fromLTWH(0, 0, 360, 800);
    expect(visibleShare(const Rect.fromLTWH(0, 750, 360, 100), viewport), 0.5);
    expect(visibleShare(const Rect.fromLTWH(0, 900, 360, 100), viewport), 0);
    expect(visibleShare(const Rect.fromLTWH(0, 10, 360, 100), viewport), 1);
    expect(eventId(), isNot(eventId()));
    expect(visibleRatio, 0.5);
    expect(visibleFor, const Duration(seconds: 1));
  });

  test('every discovery string has Bangla and the web key', () {
    expect(discoveryBn.keys.toSet(), discoveryEn.keys.toSet());
    for (final entry in discoveryBn.entries) {
      expect(entry.value.trim(), isNotEmpty, reason: entry.key);
    }
    final web = File('../web/lib/discovery.ts').readAsStringSync();
    for (final key in discoveryEn.keys) {
      expect(web, contains("'$key'"), reason: key);
    }
    for (final surface in feedSurfaces) {
      expect(discoveryEn, contains('disc.tab.$surface'));
      expect(discoveryEn, contains('disc.empty.$surface'));
    }
    for (final reason in hideReasons) {
      expect(discoveryEn, contains('disc.hide.$reason'));
    }
  });

  for (final locale in AppLocale.values) {
    group('creator (${locale.name})', () {
      testWidgets(
        'the feed fits 360×800 and counts a card seen for a second once',
        (tester) async {
          final auth = await _pump(
            tester,
            const Scaffold(body: SingleChildScrollView(child: StudioFeed())),
            locale: locale,
            routes: (auth) {
              auth.adapter.onJson(
                'GET',
                '/discovery/feed',
                _page('for_you', <Map<String, dynamic>>[_item()]),
              );
            },
          );
          expect(tester.takeException(), isNull);
          // For you, Trending, New, Following, Saved.
          expect(find.byType(ChoiceChip), findsNWidgets(5));
          expect(
            find.text(
              locale == AppLocale.bn
                  ? 'আপনার নিশের সাথে মেলে'
                  : 'Matches your niche',
            ),
            findsOneWidget,
          );
          expect(
            auth.adapter.to('GET', '/discovery/feed').single.query,
            containsPair('surface', 'for_you'),
          );
          await tester.pump(const Duration(milliseconds: 1100));
          await tester.pump(const Duration(milliseconds: 1100));
          await _leave(tester);
          final seen = _events(
            auth,
          ).where((event) => event['type'] == 'impression').toList();
          expect(seen, hasLength(1));
          expect(seen.single, containsPair('listing_id', 'listing-1'));
          expect(seen.single, containsPair('request_id', 'req-1'));
          expect(seen.single, containsPair('position', 1));
          expect(seen.single, containsPair('surface', 'for_you'));
        },
      );

      testWidgets('"Why this?" lists the card\'s reasons (M4)', (tester) async {
        await _pump(
          tester,
          const Scaffold(body: SingleChildScrollView(child: StudioFeed())),
          locale: locale,
          routes: (auth) {
            auth.adapter.onJson(
              'GET',
              '/discovery/feed',
              _page('for_you', <Map<String, dynamic>>[_item()]),
            );
          },
        );
        final reason = locale == AppLocale.bn
            ? '• আপনার নিশের সাথে মেলে'
            : '• Matches your niche';
        expect(find.text(reason), findsNothing);
        await tester.tap(
          find.text(
            (locale == AppLocale.bn ? analyticsBn : analyticsEn)['sf.whyThis']!,
          ),
        );
        await settle(tester, frames: 4, step: const Duration(milliseconds: 50));
        expect(tester.takeException(), isNull);
        expect(find.text(reason), findsOneWidget);
        await _leave(tester);
      });

      testWidgets('"Not for me" asks why, then hides the deal', (tester) async {
        final auth = await _pump(
          tester,
          const Scaffold(body: SingleChildScrollView(child: StudioFeed())),
          locale: locale,
          routes: (auth) {
            auth.adapter.onJson(
              'GET',
              '/discovery/feed',
              _page('for_you', <Map<String, dynamic>>[_item()]),
            );
            auth.adapter.onJson(
              'POST',
              '/market/listings/listing-1/hide',
              <String, dynamic>{'hidden': true},
            );
          },
        );
        await tester.tap(find.text(_tr(locale, 'disc.hide')));
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(tester.takeException(), isNull);
        await tester.tap(find.text(_tr(locale, 'disc.hide.COMMISSION_LOW')));
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        final hide = auth.adapter
            .to('POST', '/market/listings/listing-1/hide')
            .single;
        expect(hide.jsonBody, containsPair('reason', 'COMMISSION_LOW'));
        expect(hide.jsonBody, containsPair('request_id', 'req-1'));
        expect(find.byType(DiscoveryDealCard), findsNothing);
      });

      testWidgets('a search goes to search; the signal is only a hash', (
        tester,
      ) async {
        final auth = await _pump(
          tester,
          const Scaffold(body: SingleChildScrollView(child: StudioFeed())),
          locale: locale,
          routes: (auth) {
            auth.adapter.onJson(
              'GET',
              '/discovery/feed',
              _page('for_you', const <Map<String, dynamic>>[]),
            );
            auth.adapter.onJson(
              'GET',
              '/discovery/search',
              _page('search', <Map<String, dynamic>>[
                _item(),
              ], requestId: 'req-2'),
            );
          },
        );
        await tester.enterText(find.byType(TextField), 'Panjabi');
        await tester.testTextInput.receiveAction(TextInputAction.search);
        await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
        expect(
          auth.adapter.to('GET', '/discovery/search').single.query,
          containsPair('q', 'Panjabi'),
        );
        expect(find.byType(DiscoveryDealCard), findsOneWidget);
        await _leave(tester);
        final events = _events(auth);
        final search = events.where((event) => event['type'] == 'search');
        expect(search.single, containsPair('query_hash', 'e3ea2e28'));
        expect(jsonEncode(events).toLowerCase(), isNot(contains('panjabi')));
      });

      testWidgets(
        'the deal page sends the feed position with take, follows the seller '
        'and lists similar deals',
        (tester) async {
          final auth = await _pump(
            tester,
            DealDetailScreen(
              deal: FeedDeal.fromJson(_item()),
              where: const FeedPosition(
                surface: 'for_you',
                requestId: 'req-1',
                position: 3,
              ),
            ),
            locale: locale,
            routes: (auth) {
              auth.adapter.onJson(
                'GET',
                '/market/listings/listing-1/me',
                <String, dynamic>{
                  'deal_mode': 'OPEN',
                  'ready': true,
                  'eligibility_problem': null,
                  'contract': null,
                },
              );
              auth.adapter.onJson(
                'POST',
                '/market/listings/listing-1/take',
                <String, dynamic>{
                  'id': 'contract-1',
                  'listing_id': 'listing-1',
                  'listing': _item(),
                  'counterpart': <String, dynamic>{'name': 'Noor Fashion'},
                  'source': 'OPEN_TAKE',
                  'status': 'ACTIVE',
                  'terms': <String, dynamic>{
                    'basis': 'PERCENT',
                    'rate_bps': 1000,
                  },
                  'links': const <Map<String, dynamic>>[],
                },
              );
              auth.adapter.onJson('POST', '/market/follows', <String, dynamic>{
                'id': 'follow-1',
              });
              auth.adapter.onJson(
                'GET',
                '/discovery/similar/listing-1',
                _page('similar', <Map<String, dynamic>>[
                  _item(id: 'listing-2', title: 'Silk saree'),
                ], requestId: 'req-3'),
              );
            },
          );
          expect(tester.takeException(), isNull);
          // Listings L9: the earn card and brief sit above the similar deals.
          await tester.scrollUntilVisible(
            find.text('Silk saree'),
            300,
            scrollable: find.byType(Scrollable).first,
          );
          expect(find.text('Silk saree'), findsOneWidget);
          final follow = find.text(_tr(locale, 'disc.follow'));
          await tester.ensureVisible(follow);
          await tester.tap(follow);
          await settle(
            tester,
            frames: 4,
            step: const Duration(milliseconds: 50),
          );
          expect(
            auth.adapter.to('POST', '/market/follows').single.jsonBody,
            containsPair('listing_id', 'listing-1'),
          );
          expect(find.text(_tr(locale, 'disc.following')), findsOneWidget);
          await tester.ensureVisible(find.byType(FilledButton));
          await tester.tap(find.byType(FilledButton));
          await settle(
            tester,
            frames: 4,
            step: const Duration(milliseconds: 50),
          );
          await tester.ensureVisible(find.byType(FilledButton));
          await tester.tap(find.byType(FilledButton));
          await settle(
            tester,
            frames: 6,
            step: const Duration(milliseconds: 50),
          );
          expect(
            auth.adapter
                .to('POST', '/market/listings/listing-1/take')
                .single
                .jsonBody,
            <String, dynamic>{
              'surface': 'for_you',
              'request_id': 'req-1',
              'position': 3,
            },
          );
          await _leave(tester);
          final dwell = _events(
            auth,
          ).where((event) => event['type'] == 'dwell');
          expect(dwell.single, containsPair('surface', 'for_you'));
          expect(dwell.single, containsPair('listing_id', 'listing-1'));
        },
      );
    });

    group('seller (${locale.name})', () {
      testWidgets(
        'Discover creators fits 360×800; one invite, then "Invite top 10" '
        'on a Free shop shows the plan notice',
        (tester) async {
          final auth = await _pump(
            tester,
            const DiscoverCreatorsScreen(),
            locale: locale,
            kind: 'SELLER',
            routes: (auth) {
              auth.adapter.onJson('GET', '/market/listings', <String, dynamic>{
                'items': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'id': 'listing-1',
                    'title_en': 'Cotton Panjabi',
                    'title_bn': 'কটন পাঞ্জাবি',
                    'status': 'ACTIVE',
                    'display_price_paisa': 100000,
                  },
                ],
              });
              auth.adapter.onJson(
                'GET',
                '/discovery/creators/recommended',
                <String, dynamic>{
                  'items': <Map<String, dynamic>>[
                    <String, dynamic>{
                      'handle': 'rimastyles',
                      'name': 'Rima Styles',
                      'level': 2,
                      'niches': <String>['mens-fashion'],
                      'reason_chips': <Map<String, dynamic>>[
                        <String, dynamic>{
                          'code': 'SOLD_SIMILAR',
                          'en': 'Sold similar deals',
                          'bn': 'একই রকম ডিল বিক্রি করেছেন',
                        },
                      ],
                      'invite_capped': false,
                    },
                  ],
                },
              );
              auth.adapter.onJson(
                'GET',
                '/discovery/creators/lookalike',
                <String, dynamic>{
                  'seed': null,
                  'items': const <Map<String, dynamic>>[],
                },
              );
              auth.adapter.onJson('POST', '/market/invites', <String, dynamic>{
                'id': 'invite-1',
              });
              auth.adapter.on(
                'POST',
                '/discovery/creators/invite-top',
                (_) => const FakeReply(<String, dynamic>{
                  'code': 'ENTITLEMENT_REQUIRED',
                  'message_en': 'Not allowed now',
                  'message_bn': 'এখন করা যাবে না',
                  'retryable': false,
                }, statusCode: 402),
              );
            },
          );
          expect(tester.takeException(), isNull);
          expect(find.text('Rima Styles'), findsOneWidget);
          expect(
            auth.adapter
                .to('GET', '/discovery/creators/recommended')
                .single
                .query,
            containsPair('listing_id', 'listing-1'),
          );
          await tester.tap(
            find.widgetWithText(
              TextButton,
              _tr(locale, 'disc.seller.inviteOne'),
            ),
          );
          await settle(
            tester,
            frames: 4,
            step: const Duration(milliseconds: 50),
          );
          expect(
            auth.adapter.to('POST', '/market/invites').single.jsonBody,
            <String, dynamic>{
              'listing_id': 'listing-1',
              'handle': 'rimastyles',
            },
          );
          await tester.tap(find.byType(FilledButton));
          await settle(
            tester,
            frames: 4,
            step: const Duration(milliseconds: 50),
          );
          expect(
            auth.adapter
                .to('POST', '/discovery/creators/invite-top')
                .single
                .jsonBody,
            <String, dynamic>{'listing_id': 'listing-1', 'count': 10},
          );
          expect(
            find.text(
              locale == AppLocale.bn ? 'এখন করা যাবে না' : 'Not allowed now',
            ),
            findsOneWidget,
          );
          expect(tester.takeException(), isNull);
        },
      );
    });
  }
}
