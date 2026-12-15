import 'package:ecomsbd/app/providers.dart';
import 'package:ecomsbd/data/auth/auth_controller.dart';
import 'package:ecomsbd/data/auth/auth_models.dart';
import 'package:ecomsbd/data/market/analytics.dart';
import 'package:ecomsbd/data/market/deals.dart';
import 'package:ecomsbd/data/market/discovery.dart';
import 'package:ecomsbd/data/market/market.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/creator_studio/discovery_feed.dart';
import 'package:ecomsbd/features/market_seller/analytics_screen.dart';
import 'package:ecomsbd/features/market_seller/seller_feed_screen.dart';
import 'package:ecomsbd/l10n/analytics_strings.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../data/auth_harness.dart';
import '../helpers.dart';
import 'commerce_harness.dart';

/// Analytics + Matching A-4 on the phone: the Analytics screen, the seller's Creators
/// feed and the creator feed's paid-work tab, at 360×800 in English and Bangla.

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
        marketRepositoryProvider.overrideWithValue(
          MarketRepository(auth.repository.api),
        ),
        dealsRepositoryProvider.overrideWithValue(
          DealsRepository(auth.repository.api),
        ),
        discoveryRepositoryProvider.overrideWithValue(
          DiscoveryRepository(auth.repository.api),
        ),
        analyticsRepositoryProvider.overrideWithValue(
          AnalyticsRepository(auth.repository.api),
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

String _tr(AppLocale locale, String key) =>
    (locale == AppLocale.bn ? analyticsBn : analyticsEn)[key]!;

Map<String, dynamic> _totals() => <String, dynamic>{
  'orders': 24,
  'delivered': 18,
  'returned': 3,
  'cancelled': 1,
  'on_way': 2,
  'finished': 21,
  'delivery_rate_bps': 8571,
  'sales_paisa': 4500000,
  'commission_paisa': 450000,
  'commission_paid_paisa': 300000,
  'commission_due_paisa': 150000,
  'back_per_taka_x100': 1000,
  'cost_per_delivered_paisa': 25000,
};

Map<String, dynamic> _report() => <String, dynamic>{
  'days': 30,
  'first_day': '2026-11-16',
  'last_day': '2026-12-15',
  'empty': false,
  'current': _totals(),
  'previous': _totals(),
  'changes': <String, dynamic>{
    'sales_paisa': <String, dynamic>{
      'pct': 12,
      'points': null,
      'new': false,
      'good': true,
    },
    'delivered': <String, dynamic>{
      'pct': null,
      'points': null,
      'new': true,
      'good': null,
    },
  },
  'other_orders_rate_bps': null,
  'series': <Map<String, dynamic>>[
    for (var i = 0; i < 5; i++)
      <String, dynamic>{
        'start': '2026-11-${16 + i * 7}',
        'orders': i + 2,
        'delivered': i + 1,
        'returned': 1,
        'on_way': 0,
        'sales_paisa': 100000 * (i + 1),
        'commission_paisa': 10000 * (i + 1),
      },
  ],
  'funnel': <String, dynamic>{'people': 300, 'orders': 24},
  'creators': <Map<String, dynamic>>[
    <String, dynamic>{
      ..._totals(),
      'creator_tenant_id': 'cr-1',
      'name': 'Mim Drapes with a fairly long creator name',
      'platform': 'FACEBOOK',
      'code': 'MIM10',
      'posts': 3,
      'clicks': 120,
      'chip': 'STAR',
    },
  ],
  'splits': <String, dynamic>{
    'platform': <Map<String, dynamic>>[
      <String, dynamic>{
        'key': 'FACEBOOK',
        'orders': 20,
        'delivery_rate_bps': 9000,
      },
    ],
    'method': <Map<String, dynamic>>[],
    'district': <Map<String, dynamic>>[],
    'district_note': null,
  },
  'heatmap': <String, dynamic>{
    'cells': <List<int>>[
      for (var r = 0; r < 5; r++)
        <int>[for (var c = 0; c < 7; c++) (r + c) % 4],
    ],
    'best': <String, dynamic>{'weekday': 5, 'slot': 3},
  },
  'insights': <Map<String, dynamic>>[
    <String, dynamic>{
      'code': 'TOP_SHARE',
      'params': <String, dynamic>{'creator': 'Mim Drapes', 'share_pct': 62},
      'action': <String, dynamic>{'kind': 'INVITE_SIMILAR'},
    },
  ],
};

Map<String, dynamic> _feed() => <String, dynamic>{
  'request_id': 'sreq-1',
  'event_surface': 'seller_for_you',
  'next_cursor': null,
  'has_listing': true,
  'followers': 2,
  'completeness': <String, dynamic>{
    'done': 4,
    'total': 6,
    'missing': <String>['cover', 'city'],
  },
  'items': <Map<String, dynamic>>[
    <String, dynamic>{
      'kind': 'POST_SOLD',
      'position': 1,
      'creator': <String, dynamic>{
        'creator_tenant_id': 'cr-1',
        'handle': 'mimdrapes',
        'name': 'Mim Drapes',
        'level': 2,
        'niches': <String>['womens-fashion'],
      },
      'invite_listing_id': 'listing-1',
      'params': <String, dynamic>{
        'delivered': 6,
        'days': 7,
        'platform': 'FACEBOOK',
        'listing_title': 'Cotton saree',
      },
      'why': <Map<String, dynamic>>[
        <String, dynamic>{
          'code': 'MATCH',
          'params': <String, dynamic>{'pct': 82},
        },
        <String, dynamic>{
          'code': 'DISTRICTS',
          'params': <String, dynamic>{
            'districts': <String>['Dhaka'],
          },
        },
      ],
      'saved': false,
      'following': false,
    },
  ],
};

/// Scroll [finder] into view at 360 px, then tap it.
Future<void> _tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pump();
  await tester.tap(finder);
}

void main() {
  test('every Analytics and feed string has Bangla', () {
    expect(analyticsBn.keys.toSet(), analyticsEn.keys.toSet());
    for (final entry in analyticsBn.entries) {
      expect(entry.value.trim(), isNotEmpty, reason: entry.key);
    }
  });

  for (final locale in AppLocale.values) {
    group('seller (${locale.name})', () {
      testWidgets('Analytics fits 360×800: short answer, KPIs, creator panel', (
        tester,
      ) async {
        final auth = await _pump(
          tester,
          const SellerAnalyticsScreen(),
          locale: locale,
          routes: (auth) {
            auth.adapter.onJson('GET', '/market/seller/analytics', _report());
            auth.adapter.onJson(
              'GET',
              '/market/seller/analytics/creators/cr-1',
              <String, dynamic>{
                'daily': <Map<String, dynamic>>[
                  for (var i = 0; i < 30; i++)
                    <String, dynamic>{
                      'day': 'd$i',
                      'orders': i % 3,
                      'posted': i == 4,
                    },
                ],
                'story': null,
                'districts': <Map<String, dynamic>>[
                  <String, dynamic>{'key': 'Dhaka', 'orders': 9},
                ],
                'methods': <Map<String, dynamic>>[],
              },
            );
          },
        );
        expect(tester.takeException(), isNull);
        expect(
          auth.adapter.to('GET', '/market/seller/analytics').single.query,
          containsPair('days', 30),
        );
        expect(
          find.byKey(const ValueKey<String>('short-answer')),
          findsOneWidget,
        );
        expect(
          find.byKey(const ValueKey<String>('kpi-sales_paisa')),
          findsOneWidget,
        );
        expect(find.text(_tr(locale, 'an.change.new')), findsOneWidget);
        await tester.scrollUntilVisible(
          find.byKey(const ValueKey<String>('creator-cr-1')),
          200,
          scrollable: find.byType(Scrollable).first,
        );
        await _tap(tester, find.byKey(const ValueKey<String>('creator-cr-1')));
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(tester.takeException(), isNull);
        expect(
          find.byKey(const ValueKey<String>('creator-panel')),
          findsOneWidget,
        );
      });

      testWidgets(
        'the Creators feed: reasons, Why this?, Not interested, Undo',
        (tester) async {
          final auth = await _pump(
            tester,
            const SellerFeedScreen(),
            locale: locale,
            routes: (auth) {
              auth.adapter.onJson('GET', '/discovery/seller/feed', _feed());
              auth.adapter.onJson(
                'POST',
                '/discovery/seller/actions',
                <String, dynamic>{'action': 'hide'},
              );
              auth.adapter.onJson(
                'POST',
                '/discovery/seller/events',
                <String, dynamic>{'accepted': 1},
              );
            },
          );
          expect(tester.takeException(), isNull);
          expect(find.byType(ChoiceChip), findsNWidgets(4));
          expect(find.byType(SellerCreatorCard), findsOneWidget);
          await tester.pump(const Duration(milliseconds: 1100));
          await tester.pump(const Duration(milliseconds: 1100));
          await _tap(tester, find.byKey(const ValueKey<String>('why-this')));
          await settle(
            tester,
            frames: 4,
            step: const Duration(milliseconds: 50),
          );
          expect(tester.takeException(), isNull);
          await _tap(
            tester,
            find.byKey(const ValueKey<String>('not-interested')),
          );
          await settle(
            tester,
            frames: 8,
            step: const Duration(milliseconds: 50),
          );
          await _tap(
            tester,
            find.byKey(const ValueKey<String>('hide-TOO_SMALL')),
          );
          await settle(
            tester,
            frames: 8,
            step: const Duration(milliseconds: 50),
          );
          final hide = auth.adapter
              .to('POST', '/discovery/seller/actions')
              .last;
          expect(hide.jsonBody, containsPair('action', 'hide'));
          expect(hide.jsonBody, containsPair('reason', 'TOO_SMALL'));
          expect(hide.jsonBody, containsPair('request_id', 'sreq-1'));
          expect(find.text(_tr(locale, 'sf.undo')), findsOneWidget);
          await _tap(tester, find.text(_tr(locale, 'sf.undo')));
          await settle(
            tester,
            frames: 8,
            step: const Duration(milliseconds: 50),
          );
          expect(
            auth.adapter.to('POST', '/discovery/seller/actions').last.jsonBody,
            containsPair('action', 'unhide'),
          );
          await tester.pumpWidget(const SizedBox.shrink());
          await settle(
            tester,
            frames: 4,
            step: const Duration(milliseconds: 50),
          );
          final events = <Map<String, dynamic>>[
            for (final r in auth.adapter.to('POST', '/discovery/seller/events'))
              for (final e in r.jsonBody['events'] as List<dynamic>)
                e as Map<String, dynamic>,
          ];
          final seen = events.where((e) => e['type'] == 'impression').toList();
          expect(seen, hasLength(1));
          expect(seen.single, containsPair('creator_tenant_id', 'cr-1'));
          expect(seen.single, containsPair('surface', 'seller_for_you'));
        },
      );
    });

    group('creator (${locale.name})', () {
      testWidgets('Paid work is early access and records interest only', (
        tester,
      ) async {
        final auth = await _pump(
          tester,
          const Scaffold(body: SingleChildScrollView(child: StudioFeed())),
          locale: locale,
          kind: 'CREATOR',
          routes: (auth) {
            auth.adapter.onJson('GET', '/discovery/feed', <String, dynamic>{
              'request_id': 'req-1',
              'surface': 'for_you',
              'items': <Map<String, dynamic>>[],
              'next_cursor': null,
            });
            auth.adapter.onJson(
              'POST',
              '/market/paid-work/interest',
              <String, dynamic>{'recorded': true},
            );
          },
        );
        await _tap(tester, find.text(_tr(locale, 'cf.tab.paid_work')));
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(tester.takeException(), isNull);
        expect(find.byType(PaidWorkCard), findsOneWidget);
        await _tap(tester, find.text(_tr(locale, 'cf.paidWant')));
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(
          auth.adapter.to('POST', '/market/paid-work/interest'),
          hasLength(1),
        );
        expect(find.text(_tr(locale, 'cf.paidThanks')), findsOneWidget);
      });
    });
  }
}
