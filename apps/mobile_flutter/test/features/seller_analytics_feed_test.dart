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

/// Analytics + Matching A-4 on the phone: the words, and the creator feed's paid-work tab at
/// 360×800 in English and Bangla. The seller's numbers are in `seller_final_screens_test.dart`,
/// the matches in `seller_creators_test.dart`.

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
