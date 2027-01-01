import 'package:ecomsbd/app/providers.dart';
import 'package:ecomsbd/data/auth/auth_controller.dart';
import 'package:ecomsbd/data/auth/auth_models.dart';
import 'package:ecomsbd/data/market/deals.dart';
import 'package:ecomsbd/data/market/discovery.dart';
import 'package:ecomsbd/data/market/listings.dart';
import 'package:ecomsbd/data/market/market.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/creator_studio/studio_deals.dart';
import 'package:ecomsbd/features/market_seller/listing_screen.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/listings_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../data/auth_harness.dart';
import '../helpers.dart';
import 'commerce_harness.dart';

/// Listings L-4 on the phone: the seller's listing page (KPIs, Creators,
/// copy link) and the creator's deal page (earn lines, estimate, qualify,
/// apply with a pitch); EN and BN at 360×800 with no overflow.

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
  required AppLocale locale,
  required String kind,
  required void Function(AuthHarness) routes,
}) async {
  final auth = AuthHarness();
  routes(auth);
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
        listingsRepositoryProvider.overrideWithValue(
          ListingsRepository(auth.repository.api),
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

const _terms = <String, dynamic>{
  'basis': 'PERCENT',
  'rate_bps': 1200,
  'customer_discount_bps': 1000,
};

void main() {
  test('every listings string has English and Bangla', () {
    expect(listingsBn.keys.toSet(), listingsEn.keys.toSet());
  });

  test('creators earn the rate of the discounted price', () {
    expect(earnFromTerms(_terms, 245000), 26460);
    final draft = ListingDraft()
      ..productId = 'p1'
      ..productPricePaisa = 245000
      ..discountPct = 10;
    expect(draftEarnPaisa(draft), 26460);
    expect(firstProblem(draft), isNull);
    expect(firstProblem(ListingDraft()), 'ls.err.product');
    expect(
      firstProblem(
        draft
          ..destination = 'WEBSITE'
          ..destinationUrl = 'http://x.com',
      ),
      'ls.err.url',
    );
    expect(takaToPaisa('২৪৫০'), 245000);
    expect(hashtagList('#Eid, kurti'), <String>['#Eid', '#kurti']);
    expect(
      const ListingTotals(
        clicks: 0,
        orders: 3,
        delivered: 1,
        earnedPaisa: 0,
      ).conversion,
      isNull,
    );
  });

  for (final locale in AppLocale.values) {
    testWidgets('the listing page shows KPIs and creators (${locale.name})', (
      tester,
    ) async {
      await _pump(
        tester,
        const ListingScreen(listingId: 'l1'),
        locale: locale,
        kind: 'SELLER',
        routes: (auth) {
          auth.adapter
            ..onJson('GET', '/market/listings/l1', <String, dynamic>{
              'id': 'l1',
              'slug': 'kurti-abc',
              'title_en':
                  'Hand-block printed cotton kurti for Eid with a long title',
              'status': 'ACTIVE',
              'display_price_paisa': 245000,
              'deal_mode': 'OPEN',
              'terms': _terms,
            })
            ..onJson(
              'GET',
              '/market/listings/l1/performance',
              <String, dynamic>{
                'totals': <String, dynamic>{
                  'clicks_30d': 1240,
                  'orders': 31,
                  'delivered': 24,
                  'earned_paisa': 635040,
                },
              },
            )
            ..onJson('GET', '/market/listings/l1/creators', <String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'c1',
                  'status': 'ACTIVE',
                  'counterpart': <String, dynamic>{
                    'name': 'Nusrat Jahan Chowdhury',
                    'handle': 'nusrat',
                  },
                  'stats': <String, dynamic>{
                    'orders': 18,
                    'delivered': 14,
                    'earned_paisa': 370440,
                  },
                },
              ],
            });
        },
      );
      expect(tester.takeException(), isNull);
      expect(find.byKey(const ValueKey<String>('lp-kpis')), findsOneWidget);
      expect(find.text('2.5%'), findsOneWidget);
      await tester.scrollUntilVisible(
        find.text('Nusrat Jahan Chowdhury'),
        300,
        scrollable: find.byType(Scrollable).first,
      );
      expect(find.text('Nusrat Jahan Chowdhury'), findsOneWidget);
      expect(find.byKey(const ValueKey<String>('lp-copy')), findsOneWidget);
    });

    testWidgets(
      'the creator deal page: earn, qualify, apply with a pitch (${locale.name})',
      (tester) async {
        final deal = FeedDeal.fromJson(const <String, dynamic>{
          'id': 'l1',
          'slug': 'kurti-abc',
          'title_en': 'Hand-block printed cotton kurti',
          'seller_name': 'Sita Fashion House',
          'display_price_paisa': 245000,
          'per_delivered_paisa': 29400,
          'deal_mode': 'APPROVAL',
        });
        final auth = await _pump(
          tester,
          DealDetailScreen(deal: deal),
          locale: locale,
          kind: 'CREATOR',
          routes: (auth) {
            auth.adapter
              ..onJson('GET', '/market/listings/l1/me', <String, dynamic>{
                'deal_mode': 'APPROVAL',
                'ready': true,
                'eligibility_problem': null,
                'contract': null,
                'terms': _terms,
                'hold_days': 10,
                'brief': <String, dynamic>{
                  'points': <String>['Soft cotton', 'Cash on delivery'],
                },
                'qualify': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'key': 'platforms',
                    'ok': true,
                    'need': <String>['FACEBOOK'],
                    'have': <String>['FACEBOOK'],
                  },
                  <String, dynamic>{
                    'key': 'min_followers',
                    'ok': true,
                    'need': 5000,
                    'have': 12000,
                  },
                ],
              })
              ..onJson('POST', '/market/listings/l1/apply', <String, dynamic>{})
              ..onJson('GET', '/discovery/similar/l1', <String, dynamic>{
                'request_id': 'r',
                'model_version': 'm',
                'surface': 'similar',
                'items': <Map<String, dynamic>>[],
              });
          },
        );
        expect(tester.takeException(), isNull);
        expect(find.byKey(const ValueKey<String>('deal-earn')), findsOneWidget);
        expect(
          find.byKey(const ValueKey<String>('deal-qualify')),
          findsOneWidget,
        );
        await tester.enterText(
          find.byKey(const ValueKey<String>('deal-pitch')),
          'I post kurti reels every week',
        );
        await tester.ensureVisible(find.byType(FilledButton));
        await tester.tap(find.byType(FilledButton));
        await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
        expect(tester.takeException(), isNull);
        expect(
          auth.adapter.to('POST', '/market/listings/l1/apply'),
          hasLength(1),
        );
        await tester.pumpWidget(const SizedBox.shrink());
        await settle(tester, frames: 4, step: const Duration(milliseconds: 50));
      },
    );
  }
}
