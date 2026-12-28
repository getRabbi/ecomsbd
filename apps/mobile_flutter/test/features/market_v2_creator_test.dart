import 'package:ecomsbd/data/hire/work.dart';
import 'package:ecomsbd/data/market/market.dart';
import 'package:ecomsbd/features/creator_studio/studio_phone_home.dart';
import 'package:ecomsbd/features/market_v2/mv_ui.dart';
import 'package:ecomsbd/features/market_v2/shop_page_screen.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'commerce_harness.dart';
import 'market_v2_harness.dart';

/// The creator's screens of Marketplace V2 at 360 × 800, in English and Bangla and with the
/// largest text the app allows.

List<Override> _creator() => <Override>[
  creatorHireProvider.overrideWithValue(true),
  creatorProfileProvider.overrideWith(
    (ref) async => const CreatorProfile(
      displayName: 'Rima Test',
      handle: 'rimatest',
      nextStep: CreatorStep.done,
      termsVersion: 'v1',
    ),
  ),
];

Future<FakeApiAdapter> _pumpHome(
  WidgetTester tester, {
  AppLocale locale = AppLocale.en,
  double scale = 1,
  ValueChanged<String>? onNavigate,
  void Function(FakeApiAdapter api)? routes,
}) => pumpV2(
  tester,
  StudioPhoneHome(onNavigate: onNavigate ?? (_) {}),
  locale: locale,
  scale: scale,
  profile: profileJson(kind: 'CREATOR'),
  overrides: _creator(),
  routes: (api) {
    api.onJson('GET', '/market/today', todayJson(seller: false));
    routes?.call(api);
  },
);

void main() {
  for (final locale in AppLocale.values) {
    for (final scale in <double>[1, 1.35]) {
      final name = '${locale.name}, text × $scale';

      testWidgets('Home: every block, in the order of the design ($name)', (
        tester,
      ) async {
        await _pumpHome(tester, locale: locale, scale: scale);
        final seen = await walk(tester, <String>[
          'studio-as-shop',
          'studio-photo',
          'today-rail',
          'studio-earnings',
          'studio-waiting',
          'studio-deals-for-you',
          'studio-sharekit',
          'deal-deck',
          'studio-level',
          'studio-views',
        ]);
        // D9: a creator is not told a match percentage.
        expect(seen.where((text) => text.contains('82')), isEmpty);
        await leave(tester);
      });

      testWidgets('a shop page fits, with its payments and deals ($name)', (
        tester,
      ) async {
        await pumpV2(
          tester,
          const ShopPageScreen(shopId: 'shop-1'),
          locale: locale,
          scale: scale,
          profile: profileJson(kind: 'CREATOR'),
          overrides: _creator(),
        );
        await walk(tester, <String>[
          'shop-deal-d-1',
          'shop-deal-d-2',
          'shop-strip',
          'reviews-block',
        ]);
        await leave(tester);
      });

      testWidgets("Today: a shop's card with its deal fits ($name)", (
        tester,
      ) async {
        await _pumpHome(tester, locale: locale, scale: scale);
        await press(tester, 'today-t-user');
        expect(byKey('today-viewer'), findsOneWidget);
        expect(byKey('today-deal'), findsOneWidget);
        expectNoOverflow(tester);
        await press(tester, 'today-close');
        expect(byKey('today-viewer'), findsNothing);
        await press(tester, 'today-add');
        expect(byKey('today-composer'), findsOneWidget);
        expectNoOverflow(tester);
        await leave(tester);
      });
    }
  }

  testWidgets('the links of Home lead where they say', (tester) async {
    final went = <String>[];
    await _pumpHome(tester, onNavigate: went.add);
    await bring(tester, 'studio-all-orders');
    await press(tester, 'studio-all-orders');
    await bring(tester, 'waiting-invite');
    await tester.tap(
      find.descendant(
        of: byKey('waiting-invite'),
        matching: find.byType(MvButton),
      ),
    );
    await bring(tester, 'studio-see-all');
    await press(tester, 'studio-see-all');
    await bring(tester, 'studio-see-level');
    await press(tester, 'studio-see-level');
    expect(went, <String>['earnings', 'work', 'opportunities', 'profile']);
    await leave(tester);
  });

  for (final n in <int>[3, 0]) {
    testWidgets('$n reviews to write', (tester) async {
      await _pumpHome(
        tester,
        routes: (api) => api.onJson(
          'GET',
          '/market/reviews/count',
          <String, dynamic>{'pending': n},
        ),
      );
      await bring(tester, 'studio-waiting');
      await rest(tester);
      expect(byKey('waiting-review'), n == 0 ? findsNothing : findsOneWidget);
      await leave(tester);
    });
  }

  testWidgets('Home asks only for what the first screen shows', (tester) async {
    final api = await _pumpHome(tester);
    expect(api.to('GET', '/market/today'), hasLength(1));
    for (final path in <String>[
      '/market/trust',
      '/market/contracts',
      '/network/profile-views',
    ]) {
      expect(api.to('GET', path), isEmpty, reason: path);
    }
    await leave(tester);
  });

  testWidgets('no money yet, few viewers, nothing to do: no rows of zeros', (
    tester,
  ) async {
    await _pumpHome(
      tester,
      routes: (api) => api
        ..onJson('GET', '/market/today', <String, dynamic>{'enabled': false})
        ..onJson('GET', '/market/creator/counts', <String, dynamic>{})
        ..onJson('GET', '/market/earnings/summary', <String, dynamic>{})
        ..onJson('GET', '/market/contracts', <String, dynamic>{'items': <J>[]})
        ..onJson('GET', '/network/access', <String, dynamic>{})
        ..onJson('GET', '/network/profile-views', <String, dynamic>{
          'shops': null,
          'suggested': <J>[
            <String, dynamic>{
              'seller_tenant_id': 'shop-1',
              'name': 'Test Boutique',
              'category': 'womens-fashion',
              'live_deals': 2,
            },
          ],
        }),
    );
    final seen = await walk(tester, <String>[
      'studio-as-shop',
      'studio-earnings',
      'studio-waiting',
      'studio-deals-for-you',
      'studio-level',
      'studio-shops',
    ]);
    expect(seen.where((text) => text.contains('৳0')), isEmpty);
    await leave(tester);
  });

  testWidgets('a match: Skip hides without a reason, then the end card', (
    tester,
  ) async {
    final api = await _pumpHome(
      tester,
      routes: (api) => api.onJson(
        'POST',
        '/market/listings/m-1/hide',
        <String, dynamic>{'ok': true},
      ),
    );
    await bring(tester, 'deal-match-m-1');
    await press(tester, 'deal-skip');
    expect(byKey('deal-match-m-2'), findsOneWidget);
    final hide = api.to('POST', '/market/listings/m-1/hide').single;
    expect(hide.jsonBody.containsKey('reason'), isFalse);
    await leave(tester);
  });

  testWidgets('Share and earn copies the words with link and code', (
    tester,
  ) async {
    String? copied;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async {
        if (call.method == 'Clipboard.setData') {
          copied = (call.arguments as Map)['text'] as String?;
        }
        return null;
      },
    );
    addTearDown(
      () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        SystemChannels.platform,
        null,
      ),
    );
    await _pumpHome(tester);
    await bring(tester, 'share-copy');
    await press(tester, 'share-copy');
    expect(
      copied,
      'Cotton saree — order here: https://ecomsbd.com/go/mimc1 · Code: MIM5',
    );
    await leave(tester);
  });

  testWidgets("the shop's own page is a preview: nothing can be pressed", (
    tester,
  ) async {
    final api = await pumpV2(tester, const ShopPageScreen());
    expect(byKey('shop-page'), findsOneWidget);
    await press(tester, 'shop-follow');
    expect(api.requests.where((r) => r.method == 'POST'), isEmpty);
    expect(api.to('GET', '/network/my-shop'), hasLength(1));
    await leave(tester);
  });
}
