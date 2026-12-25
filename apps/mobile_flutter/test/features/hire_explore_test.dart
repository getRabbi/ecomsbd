import 'package:ecomsbd/data/hire/explore.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/creator_studio/discovery_feed.dart';
import 'package:ecomsbd/features/hire/explore_screen.dart';
import 'package:ecomsbd/features/hire/hire_seen.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/hire_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../data/auth_harness.dart';
import '../helpers.dart';
import 'commerce_harness.dart';

/// V6 WP-H1.4 on the phone: Explore fits 360×800 in English and Bangla, labels
/// every number's source, filters, saves to a shortlist and compares.

Map<String, dynamic> _creator(String handle, {String source = 'L1'}) =>
    <String, dynamic>{
      'handle': handle,
      'display_name': 'Rima Styles and Everyday Fashion Reviews',
      'stats': <Map<String, dynamic>>[
        <String, dynamic>{
          'platform': 'facebook_page',
          'followers': 900000,
          'source': 'L0',
          'median_views': null,
        },
        <String, dynamic>{
          'platform': 'youtube',
          'followers': 12000,
          'source': source,
          'median_views': 5000,
        },
      ],
      'reasons': <String>['NICHE_MATCH', 'VERIFIED_CHANNEL', 'FUTURE_REASON'],
      'availability': <String, dynamic>{'status': 'OPEN', 'until': null},
      'rate_from_paisa': 300000,
      'rating': '4.8',
      'rating_avg': '4.7',
      'reviews': 3,
    };

Future<AuthHarness> _pump(WidgetTester tester, AppLocale locale) async {
  final auth = AuthHarness();
  auth.adapter
    ..onJson('GET', '/creators/explore', <String, dynamic>{
      'items': <Map<String, dynamic>>[_creator('rima'), _creator('tania')],
    })
    ..onJson('GET', '/creators/compare', <String, dynamic>{
      'items': <Map<String, dynamic>>[_creator('rima'), _creator('tania')],
    })
    ..onJson('GET', '/shortlists', <String, dynamic>{'items': <dynamic>[]})
    ..onJson('POST', '/shortlists', <String, dynamic>{
      'id': 'list-1',
      'name': 'Shortlist',
      'items': <dynamic>[],
    })
    ..onJson('POST', '/shortlists/list-1/items', <String, dynamic>{});
  tester.view.physicalSize = referencePhone * 3;
  tester.view.devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  addTearDown(() async {
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump();
    auth.dispose();
    activeAppLocale = AppLocale.en;
  });
  activeAppLocale = locale;
  await tester.pumpWidget(
    ProviderScope(
      overrides: <Override>[
        effectsModeProvider.overrideWith((ref) => EffectsMode.reduced),
        exploreRepositoryProvider.overrideWithValue(
          ExploreRepository(auth.repository.api),
        ),
        // The real one sends on close, after the test's last frame.
        hireEventsProvider.overrideWith((ref) {
          final events = DiscoveryEvents.to((batch) async {});
          ref.onDispose(events.dispose);
          return events;
        }),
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
        home: const ExploreScreen(),
      ),
    ),
  );
  await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
  return auth;
}

void main() {
  test('every hire string has English and Bangla', () {
    expect(hireBn.keys.toSet(), hireEn.keys.toSet());
    for (final sort in exploreSorts) {
      expect(hireEn['hire.ex.sort.$sort'], isNotNull, reason: sort);
    }
    for (final reason in exploreReasons) {
      expect(hireEn['hire.ex.reason.$reason'], isNotNull, reason: reason);
    }
  });

  test('a card leads with a proven channel; the query leaves out blanks', () {
    expect(ExploreCreator.fromJson(_creator('a')).lead!.platform, 'youtube');
    expect(const ExploreFilter().query, <String, dynamic>{
      'sort': 'recommended',
      'limit': 48,
    });
    expect(const ExploreFilter(q: ' rima ', verified: true).query['q'], 'rima');
    expect(
      const ExploreFilter(q: 'a').copyWith(platform: () => 'youtube'),
      const ExploreFilter(q: 'a', platform: 'youtube'),
    );
  });

  for (final locale in AppLocale.values) {
    testWidgets('Explore saves and compares at 360×800 (${locale.name})', (
      tester,
    ) async {
      final auth = await _pump(tester, locale);
      final words = locale == AppLocale.bn ? hireBn : hireEn;
      expectNoOverflow(tester);
      final save = find.byKey(const ValueKey<String>('save-rima'));
      await scrollTo(tester, save);
      // The plain average, "New" below five reviews, never the ranking number.
      expect(
        find.text(
          locale == AppLocale.bn ? '★ ৪.৭ (৩) · নতুন' : '★ 4.7 (3) · New',
        ),
        findsWidgets,
      );
      expect(find.textContaining('4.8'), findsNothing);
      await tester.ensureVisible(save);
      await settle(tester);
      expect(find.text(words['hire.ex.source.yes']!), findsWidgets);
      await tester.tap(save);
      await settle(tester);
      expect(
        auth.adapter.requests.map((r) => '${r.method} ${r.path}'),
        containsAllInOrder(<String>[
          'POST /shortlists',
          'POST /shortlists/list-1/items',
        ]),
      );
      for (final handle in <String>['rima', 'tania']) {
        final chip = find.byKey(ValueKey<String>('compare-$handle'));
        await scrollTo(tester, chip);
        await tester.ensureVisible(chip);
        await settle(tester);
        await tester.tap(chip);
        await settle(tester);
      }
      expectNoOverflow(tester);
      await tester.drag(find.byType(ListView).first, const Offset(0, 2000));
      await settle(tester);
      await tester.tap(find.byKey(const ValueKey<String>('explore-compare')));
      await settle(tester, frames: 12);
      expect(find.byType(CompareScreen), findsOneWidget);
      expectNoOverflow(tester);
    });
  }
}
